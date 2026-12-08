# CSV to SQLite Reports

A small Python and SQL portfolio project: validate an orders CSV, load it into
related SQLite tables, and export customer-level revenue and order summaries.
Uses only the Python standard library. All included records are synthetic.

## Quick start

Requires Python 3.10 or newer. Run from this directory:

```sh
python pipeline.py import --csv sample_orders.csv
python pipeline.py report
python -m unittest -v
```

Generated files are written to `output/` and excluded from Git.

The sample produces:

| Customer | Orders | Completed | Completed revenue |
|---|---:|---:|---:|
| Northwind Books | 2 | 2 | 149.50 |
| Maple Studio | 2 | 1 | 75.00 |
| Harbor Coffee | 2 | 0 | 0.00 |

## What it demonstrates

- CSV parsing, date and amount validation, and useful command-line errors.
- A normalized customer/order schema with foreign keys and an index.
- Parameterized SQL and idempotent imports using UPSERT.
- Transactional imports and a JOIN/GROUP BY report with conditional aggregation.
- Integer-cent money storage, so binary floating-point rounding does not affect totals.
- Automated tests for totals, duplicate imports, bad data, and CSV export.

## Input format

See `sample_orders.csv`. Status must be `completed`, `pending`, or `cancelled`.
Dates use YYYY-MM-DD. Amounts are non-negative and have at most two decimal
places. Reimporting an existing order ID updates that order. Reimporting a
customer ID updates its display name. A CSV cannot contain duplicate order IDs
or conflicting names for one customer ID.

## Design and limitations

`pipeline.py` contains the CLI and import/report functions; `schema.sql` defines
the tables. The report counts every order, but revenue includes completed orders
only. This is a local, single-currency learning sample, not an accounting system,
a web API, or a production service. Large files would benefit from staging-table
imports instead of validating the entire file in memory.

## Development

Created with AI coding assistance for implementation, tests, and documentation.
This is an original public sample and contains no employer code or data.
