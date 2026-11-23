# Safety

writeskew changes data on purpose: it sells the last copy twice to prove that it can. So it only works inside a sandbox it controls, and it refuses everything else.

## What the sandbox guarantees

| Guarantee | What it means |
|---|---|
| **Its own network** | Your app runs with Docker Compose on an internal network: no host ports, no privileged mode, no access to the Docker socket. writeskew adds its own Compose override; your files on disk are never changed. |
| **Your sandbox database only** | writeskew refuses any database address that resolves outside the sandbox. There is no flag to turn this off. |
| **Nothing goes out** | The app container cannot reach the internet. `writeskew doctor` proves it by trying, from inside, and checks that the attempt fails. |
| **Fake data** | Seed data is generated. writeskew never needs a copy of production. Payment, email and SMS calls go to stubs that only record them. |
| **No AI, no account** | Finding and proving a bug is plain code. No LLM, no sign-in, no telemetry. |

Run `writeskew doctor` before your first scan, and after any change to Docker. It checks Docker, the egress block (with a control that must succeed), and how many requests your server really handles at once.

!!! danger "Never point writeskew at a server you do not own"
    Scan only **local copies** of code you have the right to run. writeskew sends bursts of writes; against someone else's server, that is an attack.

<!-- include: SECURITY.md -->
