---
name: why
description: Find the rule behind a call that behaved unexpectedly
argument-hint: <try number from behaviour.evidence.jsonl> | --calls FILE [--config FOLDER]
disable-model-invocation: true
---

Run `flint why $ARGUMENTS`.

Show the user the shortest list of calls that reproduces the problem, then the rule FlintAM names as the cause and the experiments behind it. If the problem does not reproduce, say so.
