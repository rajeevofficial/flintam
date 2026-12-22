---
name: learn
description: Let FlintAM try a service in a sandbox and write its rules to behaviour.flint
argument-hint: <address or folder with flint.toml> [--reset "..."] [--fresh] [--local]
disable-model-invocation: true
---

The arguments were: $ARGUMENTS

Run `flint learn TARGET [options]`. TARGET is either a local or staging address, such as `http://localhost:3000`, or the folder that holds the service's `flint.toml`. If the arguments are a target and options, pass them as they are. If they are a request in words, look for a `flint.toml` first; if there is none, use the address the user named.

The first time FlintAM learns an address it needs `--reset`, a way to put the service back to its start between tries: a command, or a call such as `"POST /__reset"`. Ask the user for it. Never make up a reset that deletes data. FlintAM finds the OpenAPI document itself, or takes `--spec FILE`; an API token goes in an environment variable named with `--token-env`.

Only run it against a host the user has named. Never add `--allow-host` yourself.

When it ends, show the user the surprises FlintAM reported: the calls that did not behave as it expected. Then say where `behaviour.flint` was written and how many rules it holds.

If FlintAM learned this service before, it recalls what it remembers and checks it first; its `Memory:` line says what changed since. Tell the user what changed. Use `--fresh` only when the user asks to start over.

If the user is signed in to the FlintAM mind, the run loads and saves memory there; its `Hosted memory:` line says what happened. Tell the user. Use `--local` when the user wants this run kept off the hosted mind.
