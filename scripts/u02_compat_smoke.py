"""Exercise the U02 server candidate with synthetic Parquet over loopback."""

import json
import os
import platform
import select
import subprocess
import sys
from datetime import date
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

import pyarrow as pa
import pyarrow.parquet as pq
from waitress import create_server


def serve():
    buffer = pa.BufferOutputStream()
    pq.write_table(pa.table({
        "session_date": pa.array([date(2025, 1, 2)], type=pa.date32()),
        "close": pa.array([Decimal("101.1200")], type=pa.decimal128(28, 4)),
    }), buffer)
    bar = pq.read_table(pa.BufferReader(buffer.getvalue())).to_pylist()[0]
    payload = json.dumps({"date": bar["session_date"].isoformat(), "close": str(bar["close"])}).encode()

    def application(environ, start_response):
        if (environ["REQUEST_METHOD"], environ["PATH_INFO"]) != ("GET", "/health"):
            start_response("404 Not Found", [("Content-Length", "0")])
            return [b""]
        start_response("200 OK", [("Content-Type", "application/json"), ("Content-Length", str(len(payload)))])
        return [payload]

    server = create_server(application, host="127.0.0.1", port=0, threads=2,
                           connection_limit=16, channel_timeout=15, max_request_body_size=16384)
    print(server.effective_port, flush=True)
    server.run()


def main():
    child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--serve"],
                             stdout=subprocess.PIPE, text=True)
    try:
        # The parent starts a fresh, local child. Disable inherited HTTP proxies.
        if not select.select([child.stdout], [], [], 15)[0]:
            raise TimeoutError("Smoke server did not announce its loopback port")
        port = int(child.stdout.readline())
        with build_opener(ProxyHandler({})).open(f"http://127.0.0.1:{port}/health", timeout=5) as response:
            result = json.load(response)
            if response.status != 200 or result != {"date": "2025-01-02", "close": "101.1200"}:
                raise RuntimeError(f"Unexpected smoke result: {response.status} {result}")
        print(json.dumps({"platform": platform.system(), "architecture": platform.machine(),
                          "uid": os.getuid(), "python": platform.python_version(),
                          "waitress": version("waitress"), "pyarrow": version("pyarrow"),
                          "status": 200, "bar": result}))
    finally:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        child.stdout.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        serve()
    else:
        main()
