"""Offline foundation commands; future online commands require explicit flags."""
import argparse
from datetime import date, datetime
import sqlite3
import json
import sys
from drift_data import __version__
from drift_data.config import ConfigError, load_config
from drift_data.enums import ExitCode

def main(argv=None):
    parser = argparse.ArgumentParser(prog="drift-data", description="Drift XOM/XLE data foundation (offline by default).")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate-config", help="Validate v1 TOML without network or credentials.")
    validate.add_argument("--config", required=True)
    doctor = commands.add_parser("doctor", help="Probe the existing subscription with explicit online opt-in.")
    doctor.add_argument("--config", required=True)
    doctor.add_argument("--online", action="store_true")
    doctor.add_argument("--credentials-file")
    doctor.add_argument("--resume", metavar="PROBE_ID")
    doctor.add_argument("--host", choices=("api.polygon.io","api.massive.com"))
    doctor.add_argument("--as-of", help="Optional timezone-aware ISO instant, frozen across continuation.")
    doctor.add_argument("--legacy-actions", action="store_true", help="Probe deprecated action routes separately; never automatic.")
    doctor.add_argument("--max-attempts", type=int, default=80)
    doctor.add_argument("--deadline-seconds", type=float, default=1200)
    review = commands.add_parser("review-probes", help="Reassess selected saved probe evidence offline.")
    review.add_argument("--config", required=True)
    review.add_argument("--probe", action="append", required=True, dest="probes")
    planning = commands.add_parser("plan-fetch", help="Freeze an offline daily-first acquisition plan.")
    planning.add_argument("--config", required=True)
    planning.add_argument("--start", required=True)
    planning.add_argument("--end")
    planning.add_argument("--selection", choices=("daily","minute","all"), default="daily")
    planning.add_argument("--minute-start")
    planning.add_argument("--actions-start")
    planning.add_argument("--as-of")
    fetching = commands.add_parser("fetch", help="Read verified cache offline or acquire with explicit --online.")
    fetching.add_argument("--config", required=True)
    selection=fetching.add_mutually_exclusive_group(required=True)
    selection.add_argument("--plan", dest="plan_id")
    selection.add_argument("--resume")
    selection.add_argument("--refresh")
    fetching.add_argument("--online", action="store_true")
    fetching.add_argument("--credentials-file")
    fetching.add_argument("--max-attempts", type=int, default=80)
    fetching.add_argument("--deadline-seconds", type=float, default=1200)
    normalizing = commands.add_parser("normalize", help="Build a partial D5 artifact from verified saved acquisitions, offline.")
    normalizing.add_argument("--config", required=True)
    normalizing.add_argument("--acquisition", required=True)
    normalizing.add_argument("--minute-acquisition", action="append", default=[], dest="minute_acquisitions")
    normalizing.add_argument('--with-actions', action='store_true', help='Include offline D6 action normalization and coverage; remains a partial artifact.')
    deriving = commands.add_parser('derive-returns', help='Derive vendor-daily returns and alignment from a verified D6 artifact, offline.')
    deriving.add_argument('--config', required=True)
    deriving.add_argument('--normalization', required=True, help='Explicit parent D6 normalization ID.')
    auditing = commands.add_parser('audit', help='Write immutable offline D8 JSON/CSV findings from a D7 artifact.')
    auditing.add_argument('--config', required=True)
    auditing.add_argument('--dataset', required=True)
    auditing.add_argument('--jump-threshold', default='0.25')
    auditing.add_argument('--require-ready', nargs='?', const='aligned_pair_ready', choices=('raw_prices_ready','regular_session_prices_ready','total_returns_ready','aligned_pair_ready','payment_metadata_ready'))
    reporting = commands.add_parser('report', help='Render a verified saved audit as offline HTML; no audit or return recomputation.')
    reporting.add_argument('--config', required=True)
    reporting.add_argument('--dataset', required=True)
    reporting.add_argument('--audit', required=True)
    reproducing = commands.add_parser('reproduce', help='Rebuild frozen raw inputs and compare saved logical tables/quality, offline.')
    reproducing.add_argument('--config', required=True)
    reproducing.add_argument('--dataset', required=True)
    reproducing.add_argument('--audit', help='Optional exact saved D8 audit; otherwise compare fresh evaluations at threshold 0.25.')
    comparing = commands.add_parser('diff', help='Compare two verified immutable D7 revisions, offline.')
    comparing.add_argument('--config', required=True)
    comparing.add_argument('--old', required=True)
    comparing.add_argument('--new', required=True)
    exporting = commands.add_parser('export', help='Write a private local replay bundle; no upload or credentials.')
    exporting.add_argument('--config', required=True)
    exporting.add_argument('--dataset', required=True)
    exporting.add_argument('--audit')
    exporting.add_argument('--output', required=True)
    exporting.add_argument('--source-root', default='.', help='Matching source checkout containing requirements.lock and pyproject.toml.')
    replaying = commands.add_parser('replay', help='Verify a bundle and rebuild in a new local directory, offline.')
    replaying.add_argument('--bundle', required=True)
    replaying.add_argument('--output', required=True)
    accepting = commands.add_parser('resolve-pilot', help='Verify the frozen pilot journal/identity resolution as an offline review candidate.')
    accepting.add_argument('--config', required=True)
    accepting.add_argument('--dataset', required=True)
    accepting.add_argument('--audit', required=True)
    accepting.add_argument('--identity-receipt', action='append', required=True)
    accepting.add_argument('--documents', required=True)
    options = commands.add_parser("options", help="Discover one dated expiry or probe one daily option bar.")
    options.add_argument("--config", required=True)
    options.add_argument("--underlying", required=True)
    options.add_argument("--session", type=date.fromisoformat, required=True)
    options.add_argument("--expiry", type=date.fromisoformat, required=True)
    options.add_argument("--contract", help="Probe this option ticker instead of discovering listings.")
    options.add_argument("--show-listings", action="store_true", help="Include offline contract and listing rows.")
    mode = options.add_mutually_exclusive_group(required=True)
    mode.add_argument("--online", action="store_true")
    mode.add_argument("--snapshot", help="Verify a published snapshot offline.")
    plan = commands.add_parser("options-plan", help="Preview daily requests from saved chains.")
    plan.add_argument("--chain", action="append", required=True)
    plan.add_argument("--ticker", action="append", default=[])
    plan.add_argument("--right", choices=["call", "put", "both"], default="both")
    for key in ("strike-min", "strike-max", "expiry-min", "expiry-max"):
        plan.add_argument("--" + key)
    start = commands.add_parser("options-start", help="Create a fresh paused job offline.")
    start.add_argument("--plan", required=True)
    start.add_argument("--reuse", help="Reuse verified matches from this earlier job.")
    run = commands.add_parser("options-run", help="Run or resume a bounded batch.")
    run.add_argument("--online", action="store_true", required=True)
    run.add_argument("--limit", type=int, default=20)
    cancel = commands.add_parser("options-cancel", help="Stop a job at a request boundary.")
    audit = commands.add_parser("options-audit", help="Rebuild coverage and daily tables offline.")
    audit.add_argument("--acquisition", help="Underlying daily acquisition for session alignment.")
    for command in (plan, start, run, cancel, audit):
        command.add_argument("--config", required=True)
    for command in (run, cancel, audit):
        command.add_argument("--job", required=True)
    verify_options = commands.add_parser("options-verify", help="Verify a local options ZIP offline.")
    verify_options.add_argument("--bundle", required=True)
    health = commands.add_parser("options-health", help="Explain a saved option job or import offline.")
    health.add_argument("--workspace", required=True)
    health.add_argument("--id", required=True)
    args = parser.parse_args(argv)
    if args.command == "options-health":
        from pathlib import Path
        from .option_health import saved_health
        from .storage.store import StorageError
        try:
            print(json.dumps(saved_health(Path(args.workspace), args.id), sort_keys=True))
        except (OSError, sqlite3.Error, StorageError, ValueError, KeyError, TypeError):
            print("options_health_unavailable", file=sys.stderr)
            return int(ExitCode.INTEGRITY)
        return int(ExitCode.OK)
    if args.command == "options-verify":
        from drift_data.option_export import open_bundle, MAX_BYTES
        from drift_data.storage.store import StorageError
        try:
            with open(args.bundle, "rb") as stream:
                manifest, tables = open_bundle(stream.read(MAX_BYTES + 1))
        except (OSError, StorageError, ValueError, TypeError, OverflowError, IndexError):
            print("invalid_options_bundle", file=sys.stderr)
            return int(ExitCode.INTEGRITY)
        print(json.dumps({"job": manifest["audit"]["job"], "manifest_hash": manifest["manifest_hash"],
                          "rows": {name: len(rows) for name, rows in tables.items()}}, sort_keys=True))
        return int(ExitCode.OK)
    if args.command == "options" and args.show_listings and (args.online or args.contract):
        parser.error("--show-listings requires a chain --snapshot")
    if args.command == 'replay':
        from drift_data.reproduction.bundle import replay
        from drift_data.schemas import ContractError
        from drift_data.storage.store import StorageError
        try:
            result = replay(args.bundle,args.output)
        except (StorageError,ContractError,OSError,sqlite3.Error,ValueError,TypeError,KeyError,IndexError):
            print('replay_integrity_failed',file=sys.stderr)
            return int(ExitCode.INTEGRITY)
        print(json.dumps(result,sort_keys=True))
        return int(ExitCode.OK)
    try:
        config = load_config(args.config)
    except ConfigError as error:
        print(str(error), file=sys.stderr)
        return int(ExitCode.CONTRACT)
    if args.command.startswith("options-"):
        from drift_data.option_plan import save_plan
        from drift_data.option_download import start, run, cancel
        from drift_data.option_audit import audit
        from drift_data.provider.errors import ProviderError
        from drift_data.storage.store import StorageError
        try:
            if args.command == "options-plan":
                result = save_plan(config.data_root, args.chain, right=args.right, tickers=args.ticker,
                                   strike_min=args.strike_min, strike_max=args.strike_max,
                                   expiry_min=args.expiry_min, expiry_max=args.expiry_max)
            elif args.command == "options-start":
                result = start(config.data_root, args.plan, reuse=args.reuse)
            elif args.command == "options-run":
                result = run(config.data_root, args.job, online=args.online, limit=args.limit)
            elif args.command == "options-cancel":
                result = cancel(config.data_root, args.job)
            else:
                result = audit(config, args.job, acquisition=args.acquisition)
        except KeyboardInterrupt:
            print("Interrupted. Completed option requests are saved.", file=sys.stderr)
            return 130
        except ProviderError as error:
            result = {"status": error.code.value}
        except (ValueError, StorageError, OSError, sqlite3.Error, ArithmeticError, KeyError, TypeError):
            result = {"status": "invalid_selection_or_evidence"}
        print(json.dumps(result, sort_keys=True))
        return 0 if result.get("status") in (None, "paused", "complete", "cancelled") else 1
    if args.command == "options":
        from drift_data.options import Selection, acquire, inspect
        from drift_data.provider.errors import ProviderError
        from drift_data.storage.store import StorageError
        try:
            selection = Selection(args.underlying, args.session, args.expiry, args.contract)
            if args.online:
                result = acquire(config.data_root, selection, online=True)
            else:
                result = inspect(config.data_root, selection, args.snapshot, include_tables=args.show_listings)
        except ProviderError as error:
            result = {"status": error.code.value}
        except (ValueError, StorageError, OSError, sqlite3.Error, ArithmeticError):
            result = {"status": "invalid_selection_or_evidence"}
        print(json.dumps(result, sort_keys=True))
        return 0 if result["status"] in ("observed", "empty") else 1
    if args.command == 'resolve-pilot':
        from drift_data.acceptance import resolve
        from drift_data.storage.store import StorageError
        from drift_data.schemas import ContractError
        try:
            result,code=resolve(config,args.dataset,args.audit,args.identity_receipt,args.documents)
        except (StorageError,ContractError,OSError,sqlite3.Error,ValueError,TypeError,KeyError,IndexError):
            print('pilot_resolution_integrity_failed',file=sys.stderr)
            return int(ExitCode.INTEGRITY)
        print(json.dumps(result,sort_keys=True))
        return code
    if args.command in {'reproduce','diff','export'}:
        from drift_data.reproduction.run import reproduce, diff
        from drift_data.reproduction.bundle import export_bundle
        from drift_data.schemas import ContractError
        from drift_data.storage.store import StorageError
        try:
            code = 0
            if args.command == 'reproduce':result,code = reproduce(config,args.dataset,args.audit)
            elif args.command == 'diff':result = diff(config,args.old,args.new)
            else:result = export_bundle(config,args.dataset,args.output,audit_id=args.audit,source_root=args.source_root)
        except (StorageError,ContractError,OSError,sqlite3.Error,ValueError,TypeError,KeyError,IndexError):
            print(args.command+'_integrity_failed',file=sys.stderr)
            return int(ExitCode.INTEGRITY)
        print(json.dumps(result,sort_keys=True))
        return code
    if args.command == 'report':
        from drift_data.reporting.run import report
        from drift_data.schemas import ContractError
        from drift_data.storage.store import StorageError
        try:
            result=report(config,args.dataset,args.audit)
        except (StorageError,ContractError,OSError,sqlite3.Error,ValueError,TypeError,KeyError,IndexError):
            print('report_integrity_failed',file=sys.stderr)
            return int(ExitCode.INTEGRITY)
        print(json.dumps(result,sort_keys=True))
        return int(ExitCode.OK)
    if args.command == 'audit':
        from drift_data.quality.run import audit
        from drift_data.schemas import ContractError
        from drift_data.storage.store import StorageError
        try:
            result,code=audit(config,args.dataset,jump_threshold=args.jump_threshold,require_ready=args.require_ready)
        except ContractError:
            print('audit_contract_failed',file=sys.stderr)
            return int(ExitCode.CONTRACT)
        except (StorageError,OSError,sqlite3.Error,ValueError,TypeError,KeyError):
            print('audit_integrity_failed',file=sys.stderr)
            return int(ExitCode.INTEGRITY)
        print(json.dumps(result,sort_keys=True))
        return code
    if args.command == 'derive-returns':
        from drift_data.normalization.daily_run import derive
        from drift_data.schemas import ContractError
        from drift_data.storage.store import StorageError
        try:
            result = derive(config,args.normalization)
        except ContractError:
            print('daily_return_contract_failed',file=sys.stderr)
            return int(ExitCode.CONTRACT)
        except (StorageError,OSError,sqlite3.Error,ValueError,TypeError,KeyError):
            print('daily_return_integrity_failed',file=sys.stderr)
            return int(ExitCode.INTEGRITY)
        print(json.dumps(result,sort_keys=True))
        return int(ExitCode.OK)
    if args.command == "normalize":
        from drift_data.normalization.run import normalize
        from drift_data.schemas import ContractError
        from drift_data.storage.store import StorageError
        try:
            result = normalize(config,args.acquisition,args.minute_acquisitions,with_actions=args.with_actions)
        except (ContractError,StorageError,OSError,sqlite3.Error,ValueError,TypeError,KeyError):
            print("normalization_failed",file=sys.stderr)
            return int(ExitCode.INTEGRITY)
        print(json.dumps(result,sort_keys=True))
        return int(ExitCode.OK)
    if args.command in {"plan-fetch","fetch"}:
        from drift_data.acquisition.plan import create_plan
        from drift_data.acquisition.fetch import fetch
        from drift_data.provider.errors import ProviderError, FailureCode
        from drift_data.storage.store import StorageError
        try:
            if args.command=="plan-fetch":
                captured=datetime.fromisoformat(args.as_of.replace("Z","+00:00")) if args.as_of else None
                result=create_plan(config,start=args.start,end=args.end,selection=args.selection,
                                   minute_start=args.minute_start,actions_start=args.actions_start,as_of=captured)
                print(json.dumps({k:result[k] for k in ("plan_id","selection","dates","estimate")},sort_keys=True))
                return int(ExitCode.OK)
            result=fetch(config,plan_id=args.plan_id,resume=args.resume,refresh=args.refresh,online=args.online,
                         credentials_file=args.credentials_file,max_attempts=args.max_attempts,deadline_seconds=args.deadline_seconds)
        except ProviderError as error:
            print(error.code.value,file=sys.stderr)
            return int(ExitCode.CONTRACT if error.code==FailureCode.OFFLINE else ExitCode.ACCESS)
        except (StorageError,OSError,sqlite3.Error):
            print("acquisition_integrity_failed",file=sys.stderr)
            return int(ExitCode.INTEGRITY)
        except (ValueError,TypeError,KeyError):
            print("acquisition_contract_failed",file=sys.stderr)
            return int(ExitCode.CONTRACT)
        safe={k:result[k] for k in ("acquisition_id","plan_id","status","dataset_ready")}
        if "groups" in result:safe.update(groups=result["groups"],attempts_total=result["attempts_total"])
        print(json.dumps(safe,sort_keys=True))
        if result["status"] in {"credentials_unavailable","authentication_failed"}:return int(ExitCode.ACCESS)
        if result["status"]!="complete":return int(ExitCode.INCOMPLETE)
        return int(ExitCode.OK if all(not g["requested"] or g["coverage_complete"] for g in result["groups"].values()) else ExitCode.QUALITY)
    if args.command == "review-probes":
        from drift_data.provider.probe_review import review
        from drift_data.provider.errors import ProviderError
        from drift_data.storage.store import StorageError
        from drift_data.schemas import ContractError
        try:
            result=review(config,args.probes)
        except (StorageError,ContractError,ProviderError,OSError,sqlite3.Error,ValueError,TypeError,KeyError):
            print("probe_review_failed",file=sys.stderr)
            return int(ExitCode.CONTRACT)
        print(json.dumps({"assessment_id":result["assessment_id"],"method_status":result["method"]["status"],"network_requests":0},sort_keys=True))
        return int(ExitCode.OK if result["method"]["status"]=="candidate_verified" else ExitCode.QUALITY)
    if args.command == "doctor":
        from drift_data.provider.doctor import run
        from drift_data.provider.errors import ProviderError
        from drift_data.storage.store import StorageError
        from drift_data.schemas import ContractError
        if not args.online:
            print("online_required",file=sys.stderr)
            return int(ExitCode.CONTRACT)
        try:
            as_of=datetime.fromisoformat(args.as_of.replace("Z","+00:00")) if args.as_of else None
            result=run(config,online=True,host=args.host,as_of=as_of,resume=args.resume,
                       credentials_file=args.credentials_file,max_attempts=args.max_attempts,
                       deadline_seconds=args.deadline_seconds,legacy=args.legacy_actions)
        except ProviderError as error:
            print(error.code.value,file=sys.stderr)
            return int(ExitCode.ACCESS)
        except (StorageError,ContractError,OSError,sqlite3.Error,ValueError,TypeError):
            print("doctor_failed",file=sys.stderr)
            return int(ExitCode.CONTRACT)
        print(json.dumps({key:result[key] for key in ("probe_id","status","attempts_total","completed_tasks","requested_tasks")},sort_keys=True))
        if result["status"] in {"credentials_unavailable","authentication_failed"}:
            return int(ExitCode.ACCESS)
        if result["status"] != "complete":
            return int(ExitCode.INCOMPLETE)
        return int(ExitCode.OK if result["method"]["status"]=="candidate_verified" else ExitCode.QUALITY)
    print(json.dumps({"status": "valid", "schema_version": config.schema_version,
                      "symbols": config.symbols, "currency": config.currency}, sort_keys=True))
    return int(ExitCode.OK)
