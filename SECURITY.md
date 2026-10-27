# Security policy

## A vulnerability in writeskew itself

Report it privately with GitHub's **private vulnerability reporting**: Security tab → "Report a vulnerability". Do not open a public issue. We reply within 3 days and agree on a fix date with you.

These are in scope, and they matter most because writeskew writes data on purpose:

- any way to make writeskew send requests or SQL **outside its sandbox** (a real database, a host port, the internet)
- the egress block failing without `writeskew doctor` saying so
- code from the scanned app, or LLM output, being executed by writeskew
- secrets from the scanned app leaking into reports, logs or generated tests

## A race bug you found in another project with writeskew

writeskew finds real bugs, and some of them have security impact (double spending, coupon abuse). Treat them like vulnerabilities:

1. Scan only **local copies** of code you have the right to run. Never scan a server you do not own.
2. Report privately to that project's maintainers (their SECURITY.md, or GitHub private reporting).
3. Wait for a fix, or 90 days, or a date you agree with them, before you publish anything.
4. Credit is welcome. Naming the project before then is not.

The core team follows the same rules for the launch bug hunt (PRD, Launch plan).

## Supported versions

Before 1.0, only the latest release gets security fixes.
