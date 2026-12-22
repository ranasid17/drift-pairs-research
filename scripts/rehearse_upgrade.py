"""Exercise copied synthetic libraries against Drift release sources and this checkout."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile


def inspect(root, create):
    from ui.tests.jobs_demo import (crash, fixture_worker, FakeAdapter, bars, REQUEST,
                                    CREDENTIAL, wait_for, read_download, publish_download)
    from test_download_store import result_fixture
    from test_option_daily import (DailyTests, BEFORE, AFTER, contract, save_plan, start,
                                   run, price, response, export_bundle, open_bundle)

    def digest(data):
        return hashlib.sha256(data).hexdigest()

    if create:
        stock, _ = publish_download(root, result_fixture())
        case = DailyTests()
        case.setUp()
        try:
            case.root = root
            old, new = contract(90), contract(45)
            chains = [case.chain(BEFORE, old), case.chain(AFTER, new)]
            job = start(root, save_plan(root, chains)["plan"])["job"]
            case.adapter.send.side_effect = [
                price(old, BEFORE), response([], ticker=new["ticker"], adjusted=False)]
            run(root, job, **case.options)
        finally:
            case.doCleanups()
        if crash(root) != 23:
            raise RuntimeError("Expected a page-two interruption")
    else:
        stock, job = json.loads(sys.stdin.read())

    with fixture_worker(root, FakeAdapter([bars(6)])) as worker:
        pending = worker.submit(REQUEST, 'fixture-resume-token', CREDENTIAL)
        status = worker.status(pending)
        if status['state'] != 'interrupted' or status['completed_pages'] != 1:
            raise RuntimeError("Lost checkpoint")
        if not create:
            worker.resume(pending, CREDENTIAL)
            wait_for(worker, pending, {'completed'})
    saved = read_download(root, stock)
    folder = root / 'downloads/v1/datasets' / stock
    bundle = export_bundle(root, job)
    manifest, tables = open_bundle(bundle)
    # Read the actual archive written by the old release before re-export.
    original = root / "original-options.zip"
    if create:
        original.write_bytes(bundle)
    elif Path.cwd().resolve() == Path(__file__).resolve().parents[1]:
        from drift_data.option_input import from_bundle, from_job
        local = from_job(root, job)
        portable = from_bundle(original.read_bytes())
        def facts(source):
            return [(r.key, r.bar, r.request_status) for r in source.rows]
        if facts(local) != facts(portable) or local.selection != portable.selection:
            raise RuntimeError("Legacy archive evidence differs")
    print(json.dumps(dict(stock=stock, job=job, checkpoint=pending, rows=saved['row_count'],
                          parquet=digest((folder / 'bars.parquet').read_bytes()),
                          bundle=digest(bundle), manifest=digest(json.dumps(manifest, sort_keys=True).encode()),
                          counts={k: len(v) for k, v in tables.items()}), sort_keys=True))


def rehearse():
    current = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for version in ('v0.1.0-beta.3', 'v0.1.0-beta.4', 'candidate'):
            source = current
            if version != 'candidate':
                source = base / version
                archive = base / 'source.tar'
                subprocess.run(['git', 'archive', '-o', str(archive), version], cwd=current, check=True)
                with tarfile.open(archive) as tar:
                    tar.extractall(source, filter='data')

            def exercise(tree, path, ids=None):
                paths = ['tests/offline_guard', 'src', '.', 'tests', 'ui/tests']
                env = dict(os.environ, PYTHONPATH=os.pathsep.join(str(tree / x) for x in paths))
                return json.loads(subprocess.check_output(
                    [sys.executable, __file__, 'create' if ids is None else 'verify', str(path)],
                    cwd=tree, env=env, text=True, input=json.dumps(ids)))

            original = base / (version + '-original')
            original.mkdir()
            receipt = exercise(source, original)
            backup = shutil.copytree(original, base / (version + '-backup'))
            for label, tree in [('upgrade', current), ('rollback', source)]:
                clone = shutil.copytree(backup, base / (version + label))
                if exercise(tree, clone, [receipt['stock'], receipt['job']]) != receipt:
                    raise RuntimeError(f'{version} {label} differs')
            print(version, json.dumps(receipt), flush=True)


if __name__ == '__main__':
    if len(sys.argv) == 1:
        rehearse()
    elif len(sys.argv) == 3 and sys.argv[1] in ('create', 'verify'):
        inspect(Path(sys.argv[2]), sys.argv[1] == 'create')
    else:
        raise SystemExit("Run without arguments")
