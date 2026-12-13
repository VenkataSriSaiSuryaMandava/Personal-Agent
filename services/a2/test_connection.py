import unittest, tempfile, pathlib, sqlite3
from security import connection
class Lifecycle(unittest.TestCase):
    def test_commit_rollback_close(self):
        with tempfile.TemporaryDirectory() as t:
            path=pathlib.Path(t)/'db'
            with connection(path) as db:
                db.execute('CREATE TABLE t (v INTEGER)')
                db.execute('INSERT INTO t VALUES (1)')
            with self.assertRaises(sqlite3.ProgrammingError): db.execute('SELECT 1')
            with self.assertRaises(ValueError):
                with connection(path) as failed:
                    failed.execute('INSERT INTO t VALUES (2)')
                    raise ValueError()
            with self.assertRaises(sqlite3.ProgrammingError): failed.execute('SELECT 1')
            with connection(path) as check:
                self.assertEqual(check.execute('SELECT v FROM t').fetchall(),[(1,)])
if __name__=='__main__': unittest.main()
