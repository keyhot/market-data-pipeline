"""The broadcast manager's status contract (restructure P9, V14).

`data/broadcast_status.json` is written by `stream.broadcast.service` and read by
`ops.alerts.rules`; the number both sides must agree on lives here, in the kernel,
so ops no longer imports the stream group.
"""

# ~30 minutes of refusals at the 30 s cadence. YouTube refuses every
# transition while a fresh broadcast settles, and auto-start — not our call —
# is what normally takes it live: 51 refusals on 2026-08-18 and on 2026-09-15
# were both healthy go-lives. The threshold sits above that benign ceiling.
REFUSED_TRANSITION_ALERT_AT = 60
