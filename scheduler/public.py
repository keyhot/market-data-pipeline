"""Public interface of the scheduler app (restructure P9, design section 5).

`api` is the one caller: it starts and stops the in-process worker and reads its
status for `/health` and `/metrics` (design: a temporary app-to-app edge until the
scheduler gets its own process). No logic here; see `scheduler/worker.py`.
"""

from scheduler.service import scheduler_enabled
from scheduler.worker import start_worker, stop_worker, worker_status

__all__ = ["scheduler_enabled", "start_worker", "stop_worker", "worker_status"]
