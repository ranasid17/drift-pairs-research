"""Session-bound binary upload and confirmation."""
from dataclasses import asdict
import json
import hashlib
import hmac
import sqlite3
import time
import threading

from drift_data.option_csv import MAX_BYTES
from drift_data.option_export import MAX_BYTES as ZIP_LIMIT
from drift_data.option_import import catalog, inspect_files, reopen, save, save_examples
from drift_data.storage.store import StorageError

slots = threading.BoundedSemaphore(2)


def describe(dataset, info):
    return dict(info, sample=json.loads(json.dumps([asdict(r) for r in dataset.rows[:10]], default=str)))


def upload(env):
    size = int(env.get("CONTENT_LENGTH") or 0)
    kind = env.get("HTTP_X_IMPORT_KIND")
    if kind not in ("csv", "bundle") or env.get("CONTENT_TYPE") != "application/octet-stream":
        raise ValueError
    if not 0 < size <= (ZIP_LIMIT if kind == "bundle" else MAX_BYTES):
        raise ValueError
    split = int(env.get("HTTP_X_PRICE_BYTES", size))
    if not 0 < split <= size:
        raise ValueError
    data = env["wsgi.input"].read(size)
    if len(data) != size:
        raise ValueError
    if kind == "bundle":
        return {"bundle": data}
    files = {"prices": data[:split]}
    if split < size:
        files["listings"] = data[split:]
    return files


def handle(app, env, start, route, secret):
    if not slots.acquire(False):
        return app.error(start, '503 Service Unavailable', 'BUSY', 'Try again shortly.')
    try:
        root = app.workspace
        if route == 'example':
            result = describe(*reopen(root, save_examples(root)))
        elif route == 'list':
            result = list(catalog(root))
        elif route == 'open':
            result = describe(*reopen(root, env.get('HTTP_X_DATASET', '')))
        elif route in ('preview', 'save'):
            files = upload(env)
            dataset, info = inspect_files(files)
            now = int(time.time())
            expires = now + 600 if route == 'preview' else int(env.get('HTTP_X_EXPIRES', '0'))
            signature = hmac.new(secret.encode(), f"{info['id']}/{expires}".encode(), hashlib.sha256).hexdigest()
            if route == 'save':
                if expires <= now or not hmac.compare_digest(signature, env.get('HTTP_X_REVIEW', '')):
                    return app.error(start, '409 Conflict', 'STALE', 'Preview these files again before saving.')
                result = {'id': save(root, files, info)}
            else:
                result = dict(describe(dataset, info), review=signature, expires=expires)
        else:
            raise ValueError
        return app.response(start, '200 OK', result)
    except (ValueError, StorageError, OverflowError):
        return app.error(start, '400 Bad Request', 'INVALID_IMPORT', 'Check the file format, header and size limits.')
    except (OSError, sqlite3.Error):
        return app.error(start, '409 Conflict', 'STORAGE', 'Check available disk space and try again.')
    finally:
        slots.release()
