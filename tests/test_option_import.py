from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest

from drift_data.option_import import catalog, database, inspect_files, reopen, save
from drift_data.schemas import ContractError
from test_option_csv import HEADER, ROW, KEY, CALL


class ImportTests(unittest.TestCase):
    def test_atomic_reuse_and_rejection_lineage(self):
        files = dict(prices=HEADER + ROW + b'bad\n')
        _, info = inspect_files(files)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with ThreadPoolExecutor(2) as pool:
                keys = list(pool.map(lambda _: save(root, files, info), range(2)))
            self.assertEqual(keys[0], keys[1])
            self.assertEqual(len(list(catalog(root))), 1)
            data, saved = reopen(root, keys[0])
            self.assertIsNotNone(data.imported_at)
            self.assertEqual(saved['rejected'][0]['source_ref'], 'prices:3')
            self.assertNotEqual(inspect_files(dict(files, listings=KEY+b'\n'+CALL))[1]['id'], keys[0])
            with self.assertRaises(sqlite3.OperationalError), database(root) as db:
                db.execute('DELETE FROM imports')
                raise sqlite3.OperationalError('disk full')
            self.assertEqual(reopen(root, keys[0])[1], saved)
            with database(root) as db:
                db.execute('UPDATE imports SET prices=?', (HEADER + ROW,))
            with self.assertRaises(ContractError):
                reopen(root, keys[0])

    def test_corrupt_zip_and_no_valid_prices(self):
        with self.assertRaises(ContractError):
            inspect_files({'bundle': b'bad zip'})
        files = {'prices': HEADER}
        with self.assertRaises(ContractError):
            save(None, files, inspect_files(files)[1])

    def test_example_selection_and_replay(self):
        from drift_data.option_example import examples
        from drift_data.option_import import save_examples
        import json
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(save_examples(root), save_examples(root))
            self.assertEqual(len(list(catalog(root))), 3)
            for item in catalog(root):
                dataset, info = reopen(root, item["id"])
                self.assertEqual(info["selected"], None if "only" in dataset.source else 8)
                self.assertEqual(info["prices"], 6 if dataset.source.endswith("B") else 5)
        files = next(examples())
        evidence = json.loads(files["evidence"])
        evidence["selected"][next(iter(evidence["selected"]))] = "interrupted"
        with self.assertRaises(ContractError):
            inspect_files(dict(files, evidence=json.dumps(evidence).encode()))

    def test_low_disk_and_interrupted_publication(self):
        from drift_data.option_import import _insert
        import subprocess
        import sys
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = dict(prices=HEADER + ROW)
            _, summary = inspect_files(files)
            save(root, files, summary)
            with self.assertRaisesRegex(sqlite3.OperationalError, 'full'), database(root) as db:
                pages = db.execute("PRAGMA page_count").fetchone()[0]
                db.execute(f"PRAGMA max_page_count={pages}")
                large = dict(prices=HEADER + ROW + b"bad\n" * 5000)
                _insert(db, large, inspect_files(large)[1])
            child = """
from drift_data.option_import import database, _insert, inspect_files
from pathlib import Path
import os, sys
files = {'prices': sys.argv[2].encode()}
with database(Path(sys.argv[1])) as db:
    _insert(db, files, inspect_files(files)[1])
    os._exit(23)
"""
            result = subprocess.run([sys.executable, "-c", child, tmp, (HEADER + ROW + b'bad\n').decode()])
            self.assertEqual(result.returncode, 23)
            self.assertEqual([item["id"] for item in catalog(root)], [summary["id"]])
            self.assertEqual(reopen(root, summary["id"])[1], summary)
