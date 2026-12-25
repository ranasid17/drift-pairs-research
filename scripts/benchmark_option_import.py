"""Time a synthetic CSV through the local web application's offline endpoints."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from drift_data.option_csv import PRICES
from ui.app import Application


def fixture(rows):
    # 100 strikes on each side across five sessions per fictional symbol.
    dates = ("02", "03", "06", "07", "08")
    output = BytesIO()
    output.write((",".join(PRICES) + "\n").encode())
    for i in range(rows):
        symbol = f"TEST{i // 1000:03d}"
        session = "2025-01-" + dates[i // 200 % 5]
        side = "put" if i % 2 else "call"
        strike = 50 + i // 2 % 100
        output.write(f"{symbol},{session},2025-01-17,{side},{strike},6.00,6.50,5.80,6.10,12\n".encode())
    return output.getvalue()


def peak_bytes():
    if sys.platform not in ("darwin", "linux"):
        raise SystemExit("Peak RSS measurement requires macOS or Linux.")
    import resource
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform == "darwin" else value * 1024


def measure(app, data, rows):
    headers = {}
    env = dict(HTTP_HOST=app.authority, REQUEST_METHOD="GET")

    def call(path, content=b""):
        request = dict(env, PATH_INFO="/api/v1/" + path, CONTENT_LENGTH=str(len(content)))
        request["wsgi.input"] = BytesIO(content)
        response = app(request, lambda status, fields: headers.update(fields))
        result = json.loads(response[0])
        if "error" in result:
            raise RuntimeError(f"{path} failed: {result['error']['code']}")
        return result

    session = call("session/bootstrap")
    env.update(HTTP_COOKIE=headers["Set-Cookie"].split(";")[0],
               HTTP_ORIGIN="http://" + app.authority, HTTP_X_CSRF_TOKEN=session["csrf_token"],
               REQUEST_METHOD="POST", CONTENT_TYPE="application/octet-stream", HTTP_X_IMPORT_KIND="csv")
    start = perf_counter()
    preview = call("imports/preview", data)
    checked = perf_counter()
    env.update(HTTP_X_REVIEW=preview["review"], HTTP_X_EXPIRES=str(preview["expires"]))
    key = call("imports/save", data)["id"]
    saved = perf_counter()
    env["CONTENT_TYPE"] = "application/json"
    report = call("options/health", json.dumps({"id": key}).encode())
    end = perf_counter()
    if (preview["id"] != key or preview["prices"] != rows or report["prices"] != rows
            or len(report["rows"]) != rows or report["rejected"] or report["selected"] is not None):
        raise RuntimeError("Incomplete or inconsistent benchmark results")
    return dict(rows=rows, csv_bytes=len(data), preview_s=checked-start, confirm_s=saved-checked,
                reopen_health_s=end-saved, total_s=end-start)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=int, choices=[10_000, 25_000, 100_000])
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        app = Application(Path(directory), 8765)
        try:
            baseline = peak_bytes()
            data = fixture(args.rows)
            result = measure(app, data, args.rows)
            peak = peak_bytes()
            print(json.dumps(dict(result, peak_bytes=peak, peak_increase_bytes=peak-baseline)))
        finally:
            app.close()


if __name__ == "__main__":
    main()
