# Frello cassette server

This fork adds an independent Rust server for the claim → proof → independent
review workflow. The upstream local CLI remains separate. The server has no
SQLite dependency and does not import CLI data.

Build inside this directory with `cargo build --locked --release`.
Provide PGHOST (matching the certificate), PGDATABASE, PGUSER, PGPASSWORD,
PG_CA (PEM trust anchor), and IDENTITIES (JSON array from a secret manager).
Each identity has a unique actor string, a unique random token (at least
32 bytes), a projects array of exact keys and a read_only boolean.
Reserve the wildcard project "*" for trusted operators. The database role
needs DDL rights in its own schema. Startup installs schema.sql.

Serve behind a private network boundary on TCP 8080. Protect traffic with
TLS or a secure tunnel across untrusted links. The stateless Streamable HTTP
endpoint accepts JSON-RPC POST /mcp with Authorization Bearer and no Origin.
Use a backend client. GET /ready probes the database. Browser requests with
Origin are denied. Notifications return 202. No sessions or SSE are required.

* cassette_list accepts project, limit (default 50, maximum 100), after.
  Read structuredContent.items and pass next as after until null. ID order,
  no snapshot guarantee. List excludes evidence and history.
* cassette_get accepts id and returns the card including event history.
* cassette_create requires project and title, accepts human, agent, acceptance
  and threads (up to 32 opaque string IDs or links).
* cassette_edit patches these descriptive fields on an open card.
* cassette_claim acquires an open card or replaces an expired claim.
  Repeat with the current revision to renew a 30 minute lease.
* cassette_submit requires an active claim by the caller and UTF-8 evidence
  (up to 32768 bytes). SHA-256 covers the exact bytes. Use references for
  large artifacts. Verification of external content is the reviewer's job.
* cassette_verify requires a different identity, boolean pass and a nonempty
  verdict. Failure reopens the card and retains prior evidence in history.

All existing-card writes require id and current revision. On conflict read
again before deciding whether to retry. Check JSON-RPC errors and isError.
The state sequence is open → claimed → submitted → verified. Projects are
immutable. Writers within a project are peers, so issue separate credentials
to distinct trust principals. Tokens are loaded only at startup.

Run `python3 smoke.py` against a disposable deployment with MCP_URL,
READER (global read only), WORKER and REVIEWER (smoke-a), OTHER (smoke-b)
in the process environment. Re-run with the printed card UUID after restart.

## Human decisions

Create or edit with `question`, 1–8 distinct `options` (recommended first),
and optional `recommendation` to block claims until a decision. `info` is
supplementary text and `plan` is a list of steps. A writer explicitly given
`may_decide: true` can use `cassette_decide` with id, revision and either
`choice` (one offered string) or `reply` (free text). A reply is an instruction
to interpret, never blanket approval. The card returns to the available queue.
No external command runs. Changing approved instructions requires a new question.
