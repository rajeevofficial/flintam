---
name: what-if
description: Show what else changes if one rule of the service changes
argument-hint: '"<case or call block>" [--rules FILE]'
disable-model-invocation: true
---

Run `flint what-if $ARGUMENTS`.

This works on FlintAM's learned model only. It makes no calls to the service. Show the user the surprises: every call and state where the changed rule leads to a different answer.

To change an existing case, give the same tests it has; a case with new tests is added before the others, and FlintAM says so. Read the rule in `behaviour.flint` first. Write the change in the rule language, not in words, for example `flint what-if "cancel: case o.status = shipped -> 200, o.status = cancelled"`.
