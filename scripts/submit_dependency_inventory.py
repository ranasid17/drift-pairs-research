"""Emit GitHub dependency submission JSON from the verified installation lock."""
import datetime
import json
import os
import re
from pathlib import Path
from check_dependency_inventory import check

check(Path(__file__).resolve().parents[1])  # Reject project/lock/mirror drift.

root = Path(__file__).resolve().parents[1]
resolved = {}
for name, version in re.findall(r"^([\w.-]+)==([^\s\\]+)", (root / "requirements.lock").read_text(), re.M):
    name = re.sub(r"[-_.]+", "-", name).lower()
    resolved[name] = {
        "package_url": f"pkg:pypi/{name}@{version}",
        "relationship": "direct" if name in {"jsonschema", "exchange-calendars", "setuptools", "wheel"} else "indirect",
        "scope": "development" if name in {"setuptools", "wheel", "packaging"} else "runtime",
    }
if not resolved:
    raise SystemExit("Empty dependency inventory")
print(json.dumps({
    "version": 0, "sha": os.environ["GITHUB_SHA"], "ref": "refs/heads/main",
    "job": {"id": os.environ["GITHUB_RUN_ID"], "correlator": "drift-hash-lock-baseline"},
    "detector": {"name": "drift-hash-lock", "version": "1", "url": "https://github.com/" + os.environ["GITHUB_REPOSITORY"]},
    "scanned": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "manifests": {"requirements.lock": {"name": "requirements.lock", "file": {"source_location": "requirements.lock"}, "resolved": resolved}},
}))
