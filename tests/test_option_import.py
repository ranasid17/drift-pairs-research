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
