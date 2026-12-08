import csv
from pathlib import Path
import tempfile
import unittest

from pipeline import FIELDS, connect, customer_report, export_report, import_orders


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.db = connect(self.root / 'test.db')

    def tearDown(self):
        self.db.close()
        self.directory.cleanup()

    def write_csv(self, rows):
        path = self.root / 'input.csv'
        with path.open('w', newline='', encoding='utf-8') as handle:
            writer = csv.writer(handle)
            writer.writerow(FIELDS)
            writer.writerows(rows)
        return path

    def valid_row(self, **changes):
        row = dict(zip(FIELDS, ['O1', 'C1', 'Test Customer', '2026-01-01', '12.50', 'completed']))
        row.update(changes)
        return [row[field] for field in FIELDS]

    def test_sample_joins_and_totals(self):
        self.assertEqual(import_orders(self.db, Path(__file__).with_name('sample_orders.csv')), 6)
        report = customer_report(self.db)
        self.assertEqual([row['revenue_cents'] for row in report], [14950, 7500, 0])
        self.assertEqual(report[0]['total_orders'], 2)

    def test_reimport_updates_instead_of_duplicating(self):
        source = self.write_csv([self.valid_row()])
        import_orders(self.db, source)
        import_orders(self.db, source)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0], 1)
        import_orders(self.db, self.write_csv([self.valid_row(amount='20.00')]))
        self.assertEqual(customer_report(self.db)[0]['revenue_cents'], 2000)

    def test_invalid_batch_does_not_partially_import(self):
        source = self.write_csv([self.valid_row(), self.valid_row(order_id='O2', order_date='bad')])
        with self.assertRaises(ValueError):
            import_orders(self.db, source)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0], 0)

    def test_invalid_amounts(self):
        for amount in ['-1', 'NaN', 'Infinity', '12.345', 'not money']:
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                import_orders(self.db, self.write_csv([self.valid_row(amount=amount)]))

    def test_invalid_status_and_duplicate_ids(self):
        with self.assertRaises(ValueError):
            import_orders(self.db, self.write_csv([self.valid_row(status='unknown')]))
        with self.assertRaises(ValueError):
            import_orders(self.db, self.write_csv([self.valid_row(), self.valid_row()]))

    def test_parameterized_sql_preserves_quoted_text(self):
        name = "O'Brien'); DROP TABLE orders; --"
        import_orders(self.db, self.write_csv([self.valid_row(customer_name=name)]))
        self.assertEqual(customer_report(self.db)[0]['customer_name'], name)

    def test_foreign_keys_enforced(self):
        with self.assertRaises(Exception):
            with self.db:
                self.db.execute("INSERT INTO orders VALUES ('O1', 'missing', '2026-01-01', 100, 'completed')")

    def test_export_formats_money_and_escapes_formula_text(self):
        import_orders(self.db, self.write_csv([self.valid_row(customer_name='=1+1')]))
        output = self.root / 'report.csv'
        self.assertEqual(export_report(self.db, output), 1)
        with output.open(newline='', encoding='utf-8') as handle:
            row = next(csv.DictReader(handle))
        self.assertEqual(row['completed_revenue'], '12.50')
        self.assertEqual(row['customer_name'], "'=1+1")


if __name__ == '__main__':
    unittest.main()
