"""Path anchors of the repository: the one place that counts `__file__` parents.

Every other module imports its anchor from here, so moving a file never changes
where it reads or writes. `core/` sits one level below the repo root, so
`parents[1]` is the root. The directories are the tracked layout of the
repository (`logs/`, `data/` and `backups/` are created on use, never here).

`api/` keeps its own `Path(__file__).parent` for the templates and static files
it serves; `STATIC_DIR` is the same directory for the modules outside `api/`
that read a file in it (the world plate manifest). `model/` and `scripts/` keep
their own anchors.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
LOGS_DIR = ROOT / "logs"
CONFIG_DIR = ROOT / "config"
STATIC_DIR = ROOT / "api" / "static"
MIGRATIONS_DIR = ROOT / "db" / "migrations"
ARTIFACTS_DIR = ROOT / "model" / "artifacts"
BACKUPS_DIR = ROOT / "backups"
