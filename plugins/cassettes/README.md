# Frello cassette panel

Local macOS companion for a T3 Code project action. Use Python 3, pass,
kubectl and the system lsof on a trusted single-user workstation.
Configure `~/.config/frello/t3.json` with these non-secret settings:

* `port` – a stable local TCP port
* `project` – default Frello project key
* `prefix` – pass directory containing owner-read and owner-write
* `cwd` – working directory for the tunnel, with optional leading ~
* `forward` – argv array for kubectl port-forward, binding 127.0.0.1
  with an automatically assigned port, e.g. ["kubectl","--context=example",
  "-n","frello","port-forward","--address=127.0.0.1","svc/frello",":8080"]

Run `python3 -B plugins/cassettes/bridge.py panel`. Set the action's
auto-open Preview URL to http://127.0.0.1:PORT/#project=KEY or use #all.
The desktop helper reads the token in memory and also exposes create, list, get
and decide. Other processes running as your OS user are in the same trust
boundary. Never forward this listener, grant it to untrusted agents or use
it as a shared service. Agent MCP connections require separate scoped tokens.
Stop the foreground action to close its tunnel.

History is reconstructed from the card event log. A decision releases a
pending question to the queue. An eligible linked thread can receive a continuation.
Reload a stale card before deciding again.

## Desktop actions

The panel uses a private local configuration with a projects map keyed by
Frello project (each entry contains id and title), a dedicated pinned project
ID in hub, the T3 executable path in cli and its data directory in baseDir.
The dedicated project's title is updated every 45 seconds when the pending
count changes while the panel runs. Keep hub separate from working projects.
The project action runs bridge.py panel. The thread action runs
`python3 -B bridge.py here PROJECT_KEY` and uses T3CODE_THREAD_ID to open
the latest matching cassette, falling back to the project when unavailable.
Only local threads returned by the configured T3 CLI can be linked on creation.
Selecting an option can queue a continuation in an eligible linked thread.
Free text only saves the answer. A failed or ambiguous send is never retried
automatically. Check the thread before a manual retry. Revisions protect
against duplicate decisions. Local T3 and Frello do not share a transaction.

Run `python3 -B -m unittest test_desktop` from this directory.

## Planning and review

The project view shows intents, epics and tasks together. New ideas can stay in
Icebox until an agent moves them to ready. The form accepts a parent, visible
before/after, operator checks and completion criteria. Epics need an explicit
stop condition. The agent maintains the detailed card through MCP. Notes and
past attempts are preserved in history. Short codes support search. Copy the
UUID for API operations. Pending decisions cannot dispatch a linked thread
while prerequisites are open or the card is outside the ready queue.

## Automatic review

Set reviewEnabled to true, agentHost to the desktop identity and reviewModel to
the desired model in the local panel configuration. Set root for each project
to its checkout. The adapter starts the panel on submission if necessary.
Each desktop polls its own projects every 15 seconds while the panel runs.
New submissions carry auto_review. Older submissions stay manual.
An ephemeral Codex process gets the criteria and evidence over stdin, a
read-only sandbox and a structured output schema. It uses no chat history,
owner token or user MCP configuration. The desktop validates the digest and
writes only cassette_verify using auto-review-<agentHost> at the exact revision.
A model or transport failure is not a rejection. Temporary errors back off
for three minutes. The review queue survives desktop restarts in PostgreSQL.

A rejection requests a new turn only for one unambiguous linked local thread
when ready. Missing or ambiguous targets leave the card open for manual pickup.
Dispatch reservations under ~/.local/state/frello/retries prevent duplicate
sends across restarts. On uncertain delivery inspect T3 before retrying.
The third rejection blocks work and asks the owner to defer or return it.
Free text defers the card. Only an explicit return starts another round.
Disable reviewEnabled and restart the panel to stop consuming new submissions.
