# Lost update: one save erases another

## What happened

Request A and request B both read the same `{metric_column}`. Each one works out a new value from it and saves. The second save writes over the first, so `{metric}` ends at {burst}, not {serial}.

## Why

Between the read at line {read_line} and the save at line {write_line}, other requests read the same old value. That gap is the race window, and the last save in it wins.

## How to fix

- **Let the database do the sum.** Write `{metric_column} = {metric_column} + amount` in the save, not a value worked out in Python. The database then applies each change on top of the last one.
- **Or lock the row when you read it.** Add `FOR UPDATE` to the read at line {read_line}. A row lock makes the next request wait until the first one saves. Then it reads the saved value.
- **Or notice the clash.** A version column counts the saves of a row. With SQLAlchemy's `version_id_col`, a save fails if the row changed since you read it. Then retry the request.

## Fix example

```python
row.{metric_column} = Row.{metric_column} + amount
```

`Row` stands for your model of `{metric_table}`. The right side is SQL, so the database does the sum when it saves.
