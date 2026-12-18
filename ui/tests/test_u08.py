"""Exercise preview, job execution and catalog readback without network."""
from datetime import date
from pathlib import Path
import time
import unittest
from unittest.mock import patch
import pyarrow.parquet as pq
from drift_data.provider.transport import Policy
from ui.connection import FixtureAdapter
from ui.jobs import JobWorker
from test_connection import ConnectionTests


class DownloadFlowTests(ConnectionTests):
    def test_fixture_download_and_verified_parquet(self):
        self.app.close()
        with JobWorker(self.root, adapter=FixtureAdapter(), share_dispatch=False,
                       policy=Policy(allowed_hosts=('api.massive.com',), requests_per_minute=1000000)) as worker:
            self.start(jobs=worker)
            self.app.job_session = self.app.job_inputs
            self.connect()
            token = self.preview(ticker='NVDA', start='2025-01-02', end='2025-01-10')[1]['preview_id']
            status, job = self.call('jobs', {'preview_id': token, 'idempotency_key': 'fixture-flow-token-1'})
            self.assertEqual(status, 202)
            for _ in range(500):
                status, result = self.call('jobs/' + job['job_id'])
                if result['state'] in ('completed', 'failed'):
                    break
                time.sleep(.01)
            self.assertEqual(result['state'], 'completed', result)
            self.assertEqual(result['result']['ticker'], 'NVDA')
            parquet = Path(result['result']['location'])
            self.assertEqual(pq.read_table(parquet).num_rows, result['result']['row_count'])
            self.assertTrue(parquet.is_relative_to(self.root))
            self.assertGreater(result['result']['row_count'], 0)
            self.assertEqual(self.call('jobs/' + job['job_id'], HTTP_COOKIE='')[0], 403)
            parquet.write_bytes(b'corrupt')
            self.assertEqual(self.call('jobs/' + job['job_id'])[0], 409)


if __name__ == '__main__':
    unittest.main()
