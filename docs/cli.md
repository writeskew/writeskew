# CLI reference

Every command, its arguments and its options. This page is written from the CLI itself when the docs are built, so it always matches `writeskew --help`.

```text
writeskew [--version] [--help] COMMAND [ARGS]...
```

| Exit code | Meaning |
|---|---|
| `0` | No bug reproduced (Suspected notes do not count) |
| `1` | At least one finding was Reproduced |
| `2` | The scan could not run or finish: a bad config, Docker, a crash. Never `1`, so a script cannot mistake a crash for a bug |
| `3` | The command is not built yet |

<!-- cli-reference -->
