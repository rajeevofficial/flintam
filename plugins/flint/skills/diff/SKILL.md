---
name: diff
description: Replay the recorded experiments and show which rules changed
argument-hint: [--config FOLDER] [--accept]
disable-model-invocation: true
---

Run `flint diff $ARGUMENTS`.

Show the user each rule that changed and the experiments that show it. Only add `--accept` if the user asks you to rewrite `behaviour.flint`. Never add `--allow-host` yourself.
