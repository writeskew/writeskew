# FAQ

## Does it need an AI model or an account?

No. Finding and proving bugs is plain code that runs on your machine.

## Will it touch my production database?

No. It starts your app in its own sandbox and refuses any database outside it. See [Safety](safety.md).

## Is it a load tester?

No. A burst is a handful of requests, not thousands. It checks whether the result is correct, not how fast the server is.

## Which bugs does it find?

Four kinds: more is taken than there is (overselling), one thing is created twice, one save erases another, and a retried request runs twice. One check finds all four: the result of the burst must match the result of one at a time. See [How it works](how-it-works.md).

## Can it miss a bug?

Yes. A race depends on timing, so writeskew repeats each burst and reports how often it broke, for example "10 of 10". It only says Reproduced when the data really broke.

## Why does the generated test sometimes pass on broken code?

The test repeats the burst, but timing can still miss. Version 0.2 plans a replay that fails the same way every time.

## How is it different from tools that send requests at the same moment?

Those tools need you to pick the route and decide what "correct" means. writeskew picks the routes itself, and "correct" is what the same requests do one at a time.

## Which stacks does it support?

Version 0.1: FastAPI, SQLAlchemy 2 (sync and async), PostgreSQL 14 or later, with Docker Compose v2. More stacks come after v0.1; see the [roadmap](ROADMAP.md).

## Why the name?

Write skew is the name of a database bug: two saves that each look fine on their own break a rule together.

## What does it cost?

Nothing. It is open source under the Apache-2.0 licence.
