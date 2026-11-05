# Duplicate creation: one thing is created twice

## What happened

Request A and request B both look for the same row and find none. Each one creates it. With {n} requests at once, `{metric}` ends at {burst}, not {serial}.

## Why

Between the check at line {read_line} and the save at line {write_line}, the new row does not exist yet. That gap is the race window, and every request in it passes the check.

## How to fix

- **Let the database refuse the copy.** Add a unique constraint on `{metric_table}.{metric_column}`. A unique constraint is a rule in the database: no two rows may have the same value. The second save then fails. Catch that error and answer 409 Conflict.
- **Or skip the copy in the save.** In PostgreSQL, `INSERT … ON CONFLICT DO NOTHING` uses the same unique constraint. It skips the copy without an error.
- **A row lock does not help here.** There is no row to lock until the first request saves it.

## Fix example

```python
__table_args__ = (UniqueConstraint("{metric_column}"),)
```

Put it in your model of `{metric_table}`, and add the constraint in a migration too. Remove the duplicates that are already saved first, or the migration fails.
