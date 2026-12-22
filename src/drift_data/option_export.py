"""Portable, offline option tables for one completed job."""
from datetime import date
from decimal import Decimal
from io import BytesIO
import json
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_STORED

import pyarrow as pa
import pyarrow.parquet as pq

from .acquisition.plan import identifier
from .option_audit import audit
from .option_download import read_job
from .option_plan import MAX_REQUESTS, read_chain
from .option_tables import FIELDS, validate_table
from .schemas import ContractError
from .storage.store import Store, canonical, digest, _seal, _verify_manifest

MAX_BYTES = 64 * 1024 * 1024
NAMES = {name: name.removeprefix("option_") + ".parquet" for name in FIELDS}


def schema(name):
    fields = [pa.field("schema_version", pa.int64(), False),
              pa.field("snapshot_id", pa.string(), False),
              pa.field("source_ref", pa.string(), False)]
    for column, spec in FIELDS[name].items():
        nullable = "anyOf" in spec
        if nullable:
            spec = spec["anyOf"][0]
        if spec.get("format") == "decimal28-12":
            kind = pa.decimal128(28, 12)
        elif spec.get("format") == "date":
            kind = pa.date32()
        elif spec.get("type") == "integer":
            kind = pa.int64()
        elif column == "adjusted":
            kind = pa.bool_()
        else:
            kind = pa.string()
        fields.append(pa.field(column, kind, nullable))
    if name == "option_contracts":
        # Contract IDs include the original provider spelling of both numbers.
        fields.extend([pa.field("strike_text", pa.string(), False),
                       pa.field("shares_per_contract_text", pa.string())])
    return pa.schema(fields)


def encode(name, rows):
    validate_table(name, rows)
    layout = schema(name)
    converted = []
    for source in rows:
        row = dict(source)
        if name == "option_contracts":
            for key in ("strike", "shares_per_contract"):
                row[key + "_text"] = row[key]
            if row["additional_underlyings"] is not None:
                row["additional_underlyings"] = canonical(row["additional_underlyings"]).decode()
        for field in layout:
            value = row[field.name]
            if value is None:
                continue
            if pa.types.is_decimal(field.type):
                row[field.name] = Decimal(value)
            elif pa.types.is_date32(field.type):
                row[field.name] = date.fromisoformat(value)
        converted.append(row)
    stream = BytesIO()
    pq.write_table(pa.Table.from_pylist(converted, schema=layout), stream,
                   compression="zstd", version="2.6", use_dictionary=False)
    return stream.getvalue()


def decode(name, data, count):
    source = pq.ParquetFile(BytesIO(data))
    if (source.schema_arrow != schema(name) or source.metadata.num_rows != count
            or type(count) is not int or not 0 <= count <= 2 * MAX_REQUESTS
            or sum(source.metadata.row_group(i).total_byte_size
                   for i in range(source.num_row_groups)) > MAX_BYTES):
        raise ContractError("Invalid Parquet layout.")
    rows = source.read().to_pylist()
    for row in rows:
        if name == "option_contracts":
            for key in ("strike", "shares_per_contract"):
                text = row.pop(key + "_text")
                if (Decimal(text) if text is not None else None) != row[key]:
                    raise ContractError("Option term precision mismatch.")
                row[key] = text
            if row["additional_underlyings"] is not None:
                row["additional_underlyings"] = json.loads(row["additional_underlyings"])
        for column, value in row.items():
            if isinstance(value, Decimal):
                row[column] = format(value, "f")
            elif isinstance(value, date):
                row[column] = value.isoformat()
    validate_table(name, rows)
    return rows


def job_tables(root, job, *, require_complete=False, receipts=None):
    store = Store(root)
    with store._lock("option-run", identifier(job, 32)):
        plan, state = read_job(store, job)
        if require_complete and state["status"] != "complete":
            raise ContractError("Finish the download before exporting.")
        report = audit(SimpleNamespace(data_root=root), job, receipts=receipts)
        if require_complete and report["capabilities"]["coverage"] != "ready":
            raise ContractError("Incomplete coverage.")
        tables = {name: report.pop(name) for name in NAMES if name in report}
        contracts, listings = [], []
        selected = {(t["chain"], t["contract_id"]) for t in plan["tasks"]}
        # Keep the destination terms even when a strike filter excludes its bar.
        destinations = {(link["effective_date"], link["after_id"]) for link in tables["option_adjustments"]}
        for snapshot in plan["chains"]:
            selection, rows = read_chain(store, snapshot)
            day = str(selection.session)
            for row in rows:
                if ((snapshot, row["contract_id"]) not in selected
                        and (day, row["contract_id"]) not in destinations):
                    continue
                contracts.append(row)
                fields = ("schema_version", "snapshot_id", "source_ref", "ticker", "contract_id")
                listings.append({"session": day, **{key: row[key] for key in fields}})
        tables.update(option_contracts=contracts, option_listings=listings)
    return plan, state, report, tables


def export_bundle(root, job):
    plan, _, report, tables = job_tables(root, job, require_complete=True)
    stream = BytesIO()
    files = {}
    with ZipFile(stream, "w") as archive:
        for name, filename in NAMES.items():
            data = encode(name, tables[name])
            files[filename] = {"rows": len(tables[name]), "sha256": digest(data)}
            archive.writestr(ZipInfo(filename), data)
        manifest = _seal({"format": "drift-options-v1", "files": files, "selection": plan,
                          "audit": report})
        archive.writestr(ZipInfo("manifest.json"), canonical(manifest))
    data = stream.getvalue()
    open_bundle(data)
    return data


def check_links(plan, tables):
    terms = {(r["snapshot_id"], r["contract_id"]): r["ticker"] for r in tables["option_contracts"]}
    listings = {(r["snapshot_id"], r["contract_id"]): (r["session"], r["ticker"])
                for r in tables["option_listings"]}
    if terms.keys() != listings.keys() or any(terms[k] != value[1] for k, value in listings.items()):
        raise ContractError("Listing mismatch.")
    tasks = plan["tasks"]
    coverage = tables["option_coverage"]
    if not 1 <= len(tasks) <= MAX_REQUESTS or len(tasks) != len(coverage):
        raise ContractError("Coverage count mismatch.")
    if len({(task["session"], task["ticker"]) for task in tasks}) != len(tasks):
        raise ContractError("Duplicate contract day.")
    observed = set()
    for task, row in zip(tasks, coverage, strict=True):
        key = (task["session"], task["ticker"])
        if (listings.get((task["chain"], task["contract_id"])) != key
                or (row["session"], row["ticker"]) != key
                or row["status"] not in ("observed", "no_bar_returned")):
            raise ContractError("Coverage linkage mismatch.")
        if row["status"] == "observed":
            observed.add((row["snapshot_id"], task["session"], task["contract_id"]))
    bars = tables["option_daily_bars"]
    if len(bars) != len(observed) or observed != {
            (r["snapshot_id"], r["session"], r["contract_id"]) for r in bars}:
        raise ContractError("Daily bar linkage mismatch.")
    for link in tables["option_adjustments"]:
        before = (link["snapshot_id"], link["before_id"])
        after = (link["source_ref"].split("/")[0], link["after_id"])
        if (before not in listings or after not in listings
                or not listings[before][0] < link["effective_date"] == listings[after][0]):
            raise ContractError("Adjustment linkage mismatch.")


def open_bundle(data):
    """Read only fixed archive members in memory, with no extraction or provider access."""
    if len(data) > MAX_BYTES:
        raise ContractError("Option archive too large.")
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            expected = {*NAMES.values(), "manifest.json"}
            if (len(entries) != len(expected) or set(archive.namelist()) != expected
                    or any(entry.compress_type != ZIP_STORED or entry.flag_bits & 1 for entry in entries)):
                raise ContractError("Invalid option archive members.")
            manifest = _verify_manifest(json.loads(archive.read("manifest.json")))
            identifier(manifest["audit"]["job"], 32)
            if (manifest["format"] != "drift-options-v1" or set(manifest["files"]) != set(NAMES.values())
                    or digest(canonical(manifest["selection"])) != manifest["audit"]["plan"]):
                raise ContractError("Option manifest mismatch.")
            tables = {}
            for name, filename in NAMES.items():
                content = archive.read(filename)
                metadata = manifest["files"][filename]
                if digest(content) != metadata["sha256"]:
                    raise ContractError("Parquet digest mismatch.")
                tables[name] = decode(name, content, metadata["rows"])
            check_links(manifest["selection"], tables)
            return manifest, tables
    except (BadZipFile, KeyError, TypeError, ArithmeticError, pa.ArrowException, RecursionError):
        raise ContractError("Invalid option archive.") from None
