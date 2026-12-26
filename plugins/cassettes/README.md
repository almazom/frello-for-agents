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
The desktop helper reads the token in memory and only exposes list, get
and decide. Other processes running as your OS user are in the same trust
boundary. Never forward this listener, grant it to untrusted agents or use
it as a shared service. Agent MCP connections require separate scoped tokens.
Stop the foreground action to close its tunnel.

History is reconstructed from the card event log. A decision releases a
pending question to the queue. It does not send chat messages or start a run.
Reload a stale card before deciding again.
