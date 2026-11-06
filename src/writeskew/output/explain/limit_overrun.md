# Limit overrun: more is taken than there is

## What happened

Request A and request B both read `{table}.{column} = {limit}` before either one saves. Each one sees enough, so each one goes ahead. With {n} requests at once, `{metric}` ends at {burst}, not {serial}.

## Why

Between the read at line {read_line} and the save at line {write_line}, other requests still see the old `{column}`. That gap is the race window, and every request in it passes the check.

## How to fix

- **Lock the row when you read it.** Add `FOR UPDATE` to the read at line {read_line}. A row lock makes the next request wait until the first one saves. Then it reads the new value and stops.
- **Or check the limit inside the save.** Write `{column} = {column} - amount` with `WHERE {column} >= amount`, not a value worked out in Python. If no row changes, nothing is left: refuse the request.

## Fix example

```python
row = session.scalars(select(Row).where(Row.id == row_id).with_for_update()).one()
```

`Row` stands for your model of `{table}`. `.with_for_update()` adds `FOR UPDATE` to the read.
