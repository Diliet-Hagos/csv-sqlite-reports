"""Import a validated CSV into SQLite and export a customer-level SQL report."""
from __future__ import annotations

import argparse
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sqlite3
import sys

FIELDS = ('order_id', 'customer_id', 'customer_name', 'order_date', 'amount', 'status')
STATUSES = {'completed', 'pending', 'cancelled'}
SUMMARY_SQL = """
SELECT c.customer_id, c.name AS customer_name,
       COUNT(o.order_id) AS total_orders,
       SUM(CASE WHEN o.status = 'completed' THEN 1 ELSE 0 END) AS completed_orders,
       SUM(CASE WHEN o.status = 'pending' THEN 1 ELSE 0 END) AS pending_orders,
       SUM(CASE WHEN o.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_orders,
       SUM(CASE WHEN o.status = 'completed' THEN o.amount_cents ELSE 0 END) AS revenue_cents
FROM customers AS c
JOIN orders AS o ON o.customer_id = c.customer_id
GROUP BY c.customer_id, c.name
ORDER BY revenue_cents DESC, c.customer_id
"""


def connect(database: Path) -> sqlite3.Connection:
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    connection.executescript(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))
    return connection


def validated_rows(source: Path) -> list[dict]:
    """Validate the whole batch before writing. Amounts use integer cents."""
    result = []
    seen_orders = set()
    customers = {}
    with source.open(newline='', encoding='utf-8-sig') as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or set(reader.fieldnames) != set(FIELDS) or len(reader.fieldnames) != len(FIELDS):
            raise ValueError('CSV must contain exactly these columns: ' + ', '.join(FIELDS))
        for line, row in enumerate(reader, start=2):
            if None in row or any(row.get(field) is None for field in FIELDS):
                raise ValueError(f'Line {line}: wrong number of columns')
            clean = {key: value.strip() for key, value in row.items()}
            if any(not clean[field] for field in FIELDS):
                raise ValueError(f'Line {line}: all fields are required')
            if clean['order_id'] in seen_orders:
                raise ValueError(f'Line {line}: duplicate order_id in this CSV')
            seen_orders.add(clean['order_id'])
            customer_id = clean['customer_id']
            if customer_id in customers and customers[customer_id] != clean['customer_name']:
                raise ValueError(f'Line {line}: inconsistent name for customer {customer_id}')
            customers[customer_id] = clean['customer_name']
            try:
                parsed_date = date.fromisoformat(clean['order_date'])
                if parsed_date.isoformat() != clean['order_date']:
                    raise ValueError('Use YYYY-MM-DD')
                amount = Decimal(clean['amount'])
                if not amount.is_finite() or amount < 0 or amount > Decimal('1000000000'):
                    raise ValueError('Amount outside supported range')
                cents = amount * 100
                if cents != cents.to_integral_value():
                    raise ValueError('Amount must have at most two decimal places')
            except (ValueError, InvalidOperation) as error:
                raise ValueError(f'Line {line}: invalid date or amount') from error
            if clean['status'] not in STATUSES:
                raise ValueError(f'Line {line}: unsupported status')
            clean['amount_cents'] = int(cents)
            result.append(clean)
    return result


def import_orders(connection: sqlite3.Connection, source: Path) -> int:
    rows = validated_rows(source)
    # A single transaction rolls back the whole import if a database write fails.
    with connection:
        for row in rows:
            connection.execute(
                'INSERT INTO customers(customer_id, name) VALUES (?, ?) '
                'ON CONFLICT(customer_id) DO UPDATE SET name = excluded.name',
                (row['customer_id'], row['customer_name']),
            )
            connection.execute(
                'INSERT INTO orders(order_id, customer_id, order_date, amount_cents, status) '
                'VALUES (?, ?, ?, ?, ?) ON CONFLICT(order_id) DO UPDATE SET '
                'customer_id = excluded.customer_id, order_date = excluded.order_date, '
                'amount_cents = excluded.amount_cents, status = excluded.status',
                (row['order_id'], row['customer_id'], row['order_date'], row['amount_cents'], row['status']),
            )
    return len(rows)


def customer_report(connection: sqlite3.Connection) -> list[dict]:
    return [dict(row) for row in connection.execute(SUMMARY_SQL)]


def export_report(connection: sqlite3.Connection, destination: Path) -> int:
    rows = customer_report(connection)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fields = ['customer_id', 'customer_name', 'total_orders', 'completed_orders',
              'pending_orders', 'cancelled_orders', 'completed_revenue']
    with destination.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            row['completed_revenue'] = format(Decimal(row.pop('revenue_cents')) / 100, '.2f')
            # Do not let imported text become a spreadsheet formula on export.
            for key in ('customer_id', 'customer_name'):
                if row[key].startswith(('=', '+', '-', '@', '\t', '\r')):
                    row[key] = "'" + row[key]
            writer.writerow(row)
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    importer = commands.add_parser('import', help='Validate and import an orders CSV')
    importer.add_argument('--csv', type=Path, required=True)
    importer.add_argument('--db', type=Path, default=Path('output/orders.db'))
    reporter = commands.add_parser('report', help='Export the SQL customer summary')
    reporter.add_argument('--db', type=Path, default=Path('output/orders.db'))
    reporter.add_argument('--out', type=Path, default=Path('output/customer_report.csv'))
    args = parser.parse_args()
    if args.command == 'report' and not args.db.is_file():
        parser.error('Database does not exist. Run the import command first.')
    try:
        connection = connect(args.db)
        try:
            if args.command == 'import':
                count = import_orders(connection, args.csv)
                print(f'Imported {count} orders into {args.db}')
            else:
                count = export_report(connection, args.out)
                print(f'Exported {count} customer summaries to {args.out}')
        finally:
            connection.close()
        return 0
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
