"""U01 local, read-only prototype; no provider calls or credentials."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import json
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
DATASET = '2e54d3190717fd8c1f9b33bebf2bc45d61a2550c01c069005024e88f1a5dc34f'
DATA = ROOT / 'configs/data/normalizations' / DATASET / 'daily_prices.parquet'

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path)
        if path.path == '/':
            content = (Path(__file__).parent / 'index.html').read_bytes()
            kind = 'text/html; charset=utf-8'
        elif path.path == '/data':
            symbol = parse_qs(path.query).get('symbol', ['XOM'])[0]
            if symbol not in ('XOM', 'XLE'):
                self.send_error(400); return
            try:
                cols = ['instrument_id','session_date','open','high','low','close','volume','close_valid']
                table = pq.read_table(DATA, columns=cols, filters=[('instrument_id', '=', symbol)])
                rows = sorted(table.to_pylist(), key=lambda x: x['session_date'])
                if len(rows) > 1000: raise ValueError('preview limit')
                for row in rows:
                    row['session_date'] = row['session_date'].isoformat()
                    for key in ('open','high','low','close','volume'):
                        row[key] = str(row[key]) if row[key] is not None else None
                content = json.dumps({'dataset':DATASET,'symbol':symbol,'rows':rows}).encode()
            except Exception:
                content = json.dumps({'error':'The saved daily dataset could not be read. Check the documented local dataset and PyArrow installation.'}).encode()
            kind = 'application/json'
        else:
            self.send_error(404); return
        self.send_response(200); self.send_header('Content-Type',kind); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(content))); self.end_headers(); self.wfile.write(content)
    def log_message(self, format, *args): pass

if __name__ == '__main__':
    print('Drift prototype: http://127.0.0.1:8765', flush=True)
    HTTPServer(('127.0.0.1',8765),Handler).serve_forever()
