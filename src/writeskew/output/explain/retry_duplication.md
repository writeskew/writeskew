# Retry duplication: a retried request runs twice

## What happened

The same request arrives several times at the same moment, as it does when a client retries. Both copies do the work. When they arrive together, `{metric}` ends at {burst}, not {serial}.

## Why

Between the check at line {read_line} and the save at line {write_line}, nothing marks the work as done yet. That gap is the race window, and every copy in it goes ahead.

## How to fix

- **Save the idempotency key first.** An idempotency key is an ID the client sends with a request, the same on every retry. Save it in a table with a unique constraint before any other work. A unique constraint is a rule in the database: no two rows may have the same value. So the second copy fails to save the key: send back the first copy's result instead.
- **Saving the key after the work does not help.** Both copies finish the work before either one saves the key.

## Fix example

```python
session.execute(insert(IdempotencyKey).values(key=key))  # a retry fails here, before any work
```

`IdempotencyKey` stands for a model with a unique `key` column. `session.execute()` sends the save to the database at once, so a second copy fails before the work starts.
