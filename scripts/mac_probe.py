"""Offline probe only. Never start the app, read the user's library or contact a provider."""
import hashlib
import io
import json
import os
import platform
import ssl
import sys
from zoneinfo import ZoneInfo

import certifi
import exchange_calendars
import pandas
import pyarrow.parquet as parquet
from jsonschema import Draft202012Validator

from drift_data.acquisition.plan import source_fingerprint
from drift_data.normalization.run import runtime_dependencies
from drift_data.provider.doctor import implementation_hash
from drift_data.schemas import registry, schema_for
from ui.app import UI_ROOT

ASSETS = ("index.html", "workspace.css", "connection.js", "library.js", "coverage.js", "options.js", "imports.js")


def probe():
    os.environ["SSL_CERT_FILE"] = certifi.where()
    if not ssl.create_default_context().get_ca_certs():
        raise RuntimeError("No bundled CA certificates")
    for name in registry()["tables"]:
        Draft202012Validator.check_schema(schema_for(name))
    calendar = exchange_calendars.get_calendar("XNYS", start="2024-01-01", end="2024-01-05")
    close = calendar.session_close("2024-01-02").astimezone(ZoneInfo("America/New_York"))
    if close.hour != 16:
        raise RuntimeError("Unexpected session close")
    data = pandas.read_csv(io.StringIO("symbol,close\nTEST,6.15\n"))
    exported = io.BytesIO()
    data.to_parquet(exported, engine="pyarrow", index=False)
    exported.seek(0)
    if parquet.ParquetFile(exported).read().to_pylist() != [{"symbol": "TEST", "close": 6.15}]:
        raise RuntimeError("Parquet round trip failed")
    return {
        "kind": "OpenMarketKit internal runtime probe",
        "python": platform.python_version(), "machine": platform.machine(),
        "dependencies": runtime_dependencies(),
        "source": source_fingerprint(), "provider": implementation_hash(),
        "assets": {name: hashlib.sha256((UI_ROOT / name).read_bytes()).hexdigest() for name in ASSETS},
    }


if __name__ == "__main__":
    # safe_bundle re-enters sys.executable in a disposable Parquet decoder.
    if sys.argv[1:] == ["-m", "drift_data.option_import"]:
        from drift_data.option_export import MAX_BYTES
        from drift_data.option_import import _bundle
        from drift_data.storage.store import canonical
        sys.stdout.buffer.write(canonical(_bundle(sys.stdin.buffer.read(MAX_BYTES + 1))))
    elif sys.argv[1:]:
        raise SystemExit("Unknown probe mode")
    else:
        print(json.dumps(probe(), sort_keys=True))
