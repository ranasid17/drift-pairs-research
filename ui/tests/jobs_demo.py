"""Exercise U06 with synthetic responses and a forcibly exiting child process."""
import argparse
from datetime import date, datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

from drift_data.provider.auth import Credential
from drift_data.provider.transport import Policy
from ui.download_store import publish_download, read_download
from ui.jobs import JobError, JobWorker
from ui.provider_adapter import DailyRequest
from ui.tests.test_provider_adapter import FakeAdapter, aggregates, reference, response

CANARY = 'u06-fixture-credential-canary'
CREDENTIAL = Credential(CANARY)
REQUEST = DailyRequest('AAPL', date(2025, 1, 2), date(2025, 1, 6))
NEXT = 'https://api.massive.com/v2/aggs/ticker/AAPL/range/1/day/2025-01-02/2025-01-06?cursor=two&apiKey=' + CANARY
FAST = Policy(allowed_hosts=('api.massive.com',), requests_per_minute=1e9)


def bars(day, **changes):
    stamp = datetime(2025, 1, day, tzinfo=ZoneInfo('America/New_York'))
    return aggregates(results=[{'t': int(stamp.timestamp() * 1000), 'o': 100, 'h': 103, 'l': 99,
                                'c': 101, 'v': 1200}], **changes)


class ExitOnSecondPage(FakeAdapter):
    def send(self, url, headers, **options):
        if 'cursor=two' in url:
            os._exit(23)
        return super().send(url, headers, **options)


def wait_for(worker, job, states, *, retry=False):
    end = time.monotonic() + 10
    while time.monotonic() < end:
        status = worker.status(job)
        if status['state'] in states and (not retry or status['retry_after_seconds'] >= 2):
            return status
        time.sleep(.005)
    raise RuntimeError(f'Expected {states}. Last status was {worker.status(job)}')


def fixture_worker(root, adapter, **options):
    options.setdefault('policy', FAST)
    options.setdefault('share_dispatch', False)
    return JobWorker(root, adapter=adapter, **options)


def run_child(root, after_catalog=False):
    def exit_after_catalog(workspace, result):
        publish_download(workspace, result)
        os._exit(24)

    if after_catalog:
        adapter = FakeAdapter([reference(), bars(2)])
        publisher = exit_after_catalog
    else:
        adapter = ExitOnSecondPage([reference(), bars(2, next_url=NEXT, message=CANARY)])
        publisher = publish_download
    with fixture_worker(root, adapter, publisher=publisher) as worker:
        job = worker.submit(REQUEST, 'fixture-resume-token', CREDENTIAL)
        wait_for(worker, job, {'completed', 'failed'})
    raise RuntimeError('The process should have exited on its second page request.')


def crash(root, *, after_catalog=False):
    process = subprocess.run([sys.executable, '-m', 'ui.tests.jobs_demo', '--workspace', str(root),
                              '--child', 'catalog' if after_catalog else 'page'],
                             check=False, timeout=20, capture_output=True)
    if CANARY.encode() in process.stdout + process.stderr:
        raise RuntimeError('Synthetic credential appeared in child output.')
    return process.returncode


def show(label, value):
    print(label, json.dumps(value, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--child', choices=('catalog', 'page'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.workspace.resolve()
    if args.child:
        run_child(root, after_catalog=args.child == 'catalog')
        return
    if any(root.iterdir()):
        parser.error('Choose an existing empty fixture workspace.')
    with fixture_worker(root, FakeAdapter([reference(), bars(2, next_url=NEXT),
                                            response(status=429, headers={'Retry-After': '30'})]),
                        deadline_seconds=60) as worker:
        job = worker.submit(REQUEST, 'fixture-cancel-token', CREDENTIAL)
        show('Waiting after one page', wait_for(worker, job, {'waiting_for_rate_limit'}, retry=True))
        assert worker.submit(REQUEST, 'fixture-cancel-token', CREDENTIAL) == job
        print('Duplicate submission returned the same job ID.')
        try:
            worker.submit(REQUEST, 'fixture-competing-token', CREDENTIAL)
        except JobError as error:
            show('Competing submission', str(error))
        else:
            raise RuntimeError('Competing submission should be rejected.')
        worker.cancel(job)
        show('Cancelled', wait_for(worker, job, {'cancelled'}))

    if crash(root) != 23:
        raise RuntimeError('Unexpected child process exit code.')
    adapter = FakeAdapter([bars(6)])
    with fixture_worker(root, adapter) as worker:
        job = worker.submit(REQUEST, 'fixture-resume-token', CREDENTIAL)
        show('Interrupted after restart', worker.status(job))
        worker.resume(job, Credential('fresh-u06-fixture-credential'))
        completed = wait_for(worker, job, {'completed'})
        show('Completed', completed)
        assert len(adapter.urls) == 1 and 'cursor=two' in adapter.urls[0]
        result = read_download(root, completed['dataset_id'])
        assert result['row_count'] == 2
        print('Verified Parquet', root / 'downloads/v1/datasets' / result['dataset_id'] / 'bars.parquet')


if __name__ == '__main__':
    main()
