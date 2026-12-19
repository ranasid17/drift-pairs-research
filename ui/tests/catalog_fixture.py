"""Publish synthetic artifacts for the catalog integration checks."""
from dataclasses import replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import json
import sys

from test_provider_adapter import ProviderTests, aggregates, module, reference
from ui.download_store import publish_download


def seed(root):
    start = date(2025, 1, 2)
    stamp = int(datetime(2025, 1, 2, tzinfo=ZoneInfo("America/New_York")).timestamp() * 1000)
    bars = [{"o": 100, "h": 103, "l": 99, "c": 101, "v": 1200, "t": stamp}]
    expected = []
    for i in range(57):
        ticker = 'BRK.B' if i < 2 else 'MSFT' if i in (4, 38, 54) else 'AAPL'
        client, _ = ProviderTests().client([reference(ticker), aggregates(ticker, results=bars)])
        end = start + timedelta(days=i + 1)
        result = client.fetch(module.DailyRequest(ticker, start, end))
        # The first two share an acquisition instant, with different offsets.
        utc = '2026-01-01T00:00:00Z'
        timestamp = ('2025-12-31T19:00:00-05:00' if i == 1 else utc) if i < 2 else (
            f'2026-01-01T00:{i:02d}:00Z'
        )
        page = replace(result.pages.pages[0], retrieved_at=timestamp)
        dataset_id, _ = publish_download(root, replace(result, pages=replace(result.pages, pages=(page,))))
        expected.append({'id': dataset_id, 'ticker': ticker, 'end': end.isoformat()})
    broken = expected[-2]['id']
    (root / 'downloads/v1/datasets' / broken / 'bars.parquet').write_bytes(b'corrupt fixture')
    return {'sorted': expected[:1:-1] + sorted(expected[:2], key=lambda entry: entry['id']),
            'unavailable': broken}


if __name__ == '__main__':
    print(json.dumps(seed(Path(sys.argv[1]))))
