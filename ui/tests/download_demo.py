"""Publish a synthetic five-row download and show its review location."""
import argparse
import json
from pathlib import Path
from test_download_store import result_fixture
from ui.download_store import publish_download

parser = argparse.ArgumentParser()
parser.add_argument('--workspace', required=True, type=Path)
args = parser.parse_args()
args.workspace.mkdir(parents=True, exist_ok=True)
identifier, coverage = publish_download(args.workspace, result_fixture())
print('Synthetic artifact:', args.workspace.resolve() / 'downloads/v1/datasets' / identifier)
print('Coverage:', json.dumps(coverage, sort_keys=True))
print('Expected five closes: 101, 101, 101, 101, 101. Missing session: 2025-01-08.')
