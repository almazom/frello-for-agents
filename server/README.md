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

## Running the integration check

Use an empty disposable PostgreSQL database on the default port (5432).
Set PG_CA to the PEM contents of the issuing certificate, not a path.
The HTTP listener binds all interfaces on 8080. Restrict its network access
before starting it. In a shell already holding the required PG variables,
generate temporary test identities in memory:

```sh
export MCP_URL=http://127.0.0.1:8080/mcp
export READER=$(openssl rand -hex 32) WORKER=$(openssl rand -hex 32)
export REVIEWER=$(openssl rand -hex 32) OTHER=$(openssl rand -hex 32)
export IDENTITIES=$(python3 - <<'PY'
import os, json
print(json.dumps([
    dict(actor=name, token=os.environ[name], projects=[scope], read_only=name=="READER")
    for name,scope in [("READER","*"), ("WORKER","smoke-a"),
                       ("REVIEWER","smoke-a"), ("OTHER","smoke-b")]
]))
PY
)
./target/release/frello-server &
pid=$!
# Once GET /ready returns 200:
python3 smoke.py
kill "$pid"
unset IDENTITIES READER WORKER REVIEWER OTHER
```

This service has a separate schema and cassette tool contract. It does not
replicate local SQLite data, execute verification commands, or expose the
CLI's planner or dependency graph.
