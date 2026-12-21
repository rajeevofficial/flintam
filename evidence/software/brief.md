# Brief: three sample services with planted bugs

Date: 2026-12-10. For a fresh author who has not seen Flint's learning code.

## What you are making

Three small, stateful web services that a tool will explore by making HTTP calls, to find out how each service behaves and where it is buggy. You write each service, its API description, its true rules, and its planted bugs. You do not write or read the exploring tool. Do not open anything under `src/flint/` except the folder you write into, `src/flint/bench/services/`.

The three services:

1. `shop`: products with stock, orders, payment, shipping, cancelling and refunds.
2. `booking`: seats, holds on seats, confirming a hold, releasing it, and a waitlist (a seat points to the next waiting hold).
3. `workspace`: users with roles, projects, members, invitations, and rules about who may do what.

Make each one feel like a real small service someone would build, with rules that matter: states an item moves through, limits, permissions, and effects on other records. Each has 3 to 5 record types and 6 to 10 calls (not counting reads, lists and reset).

## Hard requirements

Each service is one folder, `src/flint/bench/services/<name>/`, containing:

- `app.py`: the service, using only the Python standard library (`http.server.ThreadingHTTPServer`, `json`). It must offer `make_server(port: int = 0, fixed: frozenset[str] = frozenset()) -> ThreadingHTTPServer` (port 0 means any free port), and `python app.py --port N [--fix b1,b2]` to run it. `fixed` lists bug ids to switch off; with every bug fixed, the service follows its true rules exactly.
- `openapi.json`: an OpenAPI 3.0 description of every call, read and list, with request and response schemas, enums for word fields, and `links` between operations where one call's response gives the id another call needs.
- `flint.toml`: the config described below.
- `true.flint`: the true rules (with every bug fixed), written in the rule language below, plus `expect` lines.
- `bugs.json`: a list of the planted bugs: `{"id": "b1", "type": "crash" | "exception" | "invariant", "call": "<call name>", "description": "<one plain sentence>"}`.
- `test_service.py` beside it is not needed; instead, a single test file `tests/test_sample_services.py` (see the end).

Behaviour rules every service must follow:

- Deterministic. `POST /__reset` brings the service back to exactly the same starting records, with the same ids and values, every time. Ids are counters starting at 1 per type, never random ids or timestamps. No clocks, no randomness, no background work.
- Callers. Every request carries a header `X-User: <user id>`. Users are records of type `user` (with at least a `role` word field) seeded at reset; requests without a valid user get 401. Every call has a caller, even where the rules ignore it.
- Reads and lists. Each record type has `GET /<plural>/{id}` returning the record as JSON and `GET /<plural>` returning a JSON list of them. A record's JSON is `{"id": n, <field>: value, ...}`, with a reference field `x` written as `"x_id": n` or null.
- Calls return JSON. Success returns the changed or created record. Refusals return a 4xx code with `{"error": "..."}`. Use 200, 201, 400, 401, 403, 404 and 409 as a normal service would.
- Starting data: a handful of records per type (2 to 5), enough that every rule can be reached within a few calls from a reset.

## The rule language

Write `true.flint` in exactly this language. The tool learns rules in it, so every true rule must be expressible in it; design your services so they are.

```
-- comments start with two dashes
world shop

record user
  role    {customer, staff}
record product
  stock   int
  price   int
record order
  status  {unpaid, paid, shipped, cancelled, refunded}
  coupon  bool
  items   int
  product -> product          -- a reference to another record (may be none)

call create_order(product p, int qty, bool coupon) as user u
  case qty < 1                 -> 400
  case p.stock >= qty          -> 201, new order(status=unpaid, coupon=coupon, items=qty, product=p), p.stock -= qty
  else                         -> 409

call cancel(order o) as user u
  case o.status in {unpaid, paid}  -> 200, o.status = cancelled, o.product.stock += o.items
  else                             -> 409

call restock(product p, int n) as user u
  case u.role != staff  -> 403
  else                  -> 200, p.stock += n

expect product.stock >= 0
```

The grammar:

- `world NAME`, then `record TYPE` blocks, then `call` blocks, then `expect` lines.
- A field is `NAME {word, word, ...}` (one of these words), `NAME int`, `NAME bool`, or `NAME -> TYPE` (a reference, which may be none). The type `user` must exist and have a `role` word field.
- `call NAME(ARG, ...) as user u`. An argument is `TYPE name` (an existing record of that type, passed as an id in the path or body), `int name`, `bool name`, or `{word, word} name`.
- A call has one or more `case CONDITION -> OUTCOME` lines and ends with `else -> OUTCOME`. The first case whose condition holds decides.
- A condition is tests joined by `and`. A test compares a path with a value, another path or a set: `=`, `!=`, `<`, `<=`, `>`, `>=`, `in {..}`, `is none`, `is not none`. A path is an argument (`qty`, `u`), an argument's field (`o.status`), or one step through a reference (`o.product.stock`). Never more than one step.
- An outcome is a status code, then effects separated by commas: `PATH = VALUE|PATH|none`, `PATH += VALUE|PATH`, `PATH -= VALUE|PATH`, `new TYPE(field=VALUE|PATH, ...)` (at most one per outcome), `delete ARG`.
- Values: whole numbers, words, `true`, `false`, `none`.
- No arithmetic beyond `+=` and `-=`, no "find the record where ...", no loops. If something needs to find a record, give a record a reference to it (a seat's `next_hold`).
- `expect TYPE.FIELD OP VALUE`, or a test over one record type, meaning it should hold for every record of that type in every state.

## The bugs

Plant 6 bugs in each service, 2 of each type, each switched off by its id in `fixed`:

- crash: some reachable sequence of calls makes the service return a 5xx (an unhandled error), or a response that breaks its own OpenAPI description. Make them need state, not a malformed request: for example, refunding an order that was never paid divides by a missing amount.
- exception: the service breaks its own pattern for a narrow case, and answers normally (2xx or 4xx) while doing it. For example: shipped orders can't be cancelled, except shipped orders with a coupon, which can.
- invariant: some sequence of ordinary calls breaks one of your `expect` lines. For example: cancelling an order twice in a particular way returns stock twice.

Every bug must be reachable from a reset in at most 6 calls, and switching it off must change the outcome of that sequence. Don't hint at bugs in names, comments in `app.py`, or the OpenAPI description. Spread them over different calls, and make them the kind of mistake a real developer makes, not a random condition. Bugs may be found by different sequences; that's fine.

## flint.toml

```toml
[service]
name = "shop"
base = "http://127.0.0.1:0"     # the harness fills the port
spec = "openapi.json"
reset = "POST /__reset"
allow = ["GET /*", "POST /*"]   # method and path globs that may be called

[identity]
header = "X-User"                # the header carries the caller's user id

[records.order]
read = "GET /orders/{id}"
list = "GET /orders"

[calls.cancel]
request = "POST /orders/{o}/cancel"   # {name} is a record argument's id
[calls.create_order]
request = "POST /orders"
body = { product_id = "p", qty = "qty", coupon = "coupon" }   # JSON key = argument
creates = "order"                      # the response is the new record
```

Every record type needs a `[records.T]` block and every call in `true.flint` a `[calls.NAME]` block whose name matches. Argument types come from `true.flint`'s call line; the tool is given a copy of the call lines without their cases.

## Checks

Write `tests/test_sample_services.py` that, for each service: starts it on a free port in a thread; checks `__reset` gives identical `GET` results twice; and for each bug, runs a sequence of calls (kept in the test, not in the service folder) that shows the bug, and asserts the outcome differs with that bug fixed. Run `python -m pytest tests/test_sample_services.py -q` until it passes.

When done, report: the three services in a few lines each, the 18 bugs, anything in the brief you had to interpret, and anything about the rule language that made a true rule hard to write. Do not commit; the session that started you freezes the files.
