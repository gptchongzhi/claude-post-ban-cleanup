"""Shared, local-only release metadata and backup capacity reporting."""
import json
from pathlib import Path
import shutil
import sys

APP_VERSION = "1.1.0"


def add_utility_commands(commands) -> None:
    commands.add_parser("doctor", help="Read-only environment, package and capability checks")
    p = commands.add_parser("restore", help="Preview filesystem recovery; --execute requires confirmation")
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--receipt", type=Path, required=True)
    p.add_argument("--execute", action="store_true")


def capacity(home: Path, walk, targets=()) -> dict:
    backup_bytes = sum(e.get("size", 0) for p in (home / ".claude", home / ".claude.json")
                       for e in walk(p))
    # Include selected moves conservatively: a cross-volume move may copy.
    move_bytes = sum(e.get("bytes", 0) for e in targets)
    required = backup_bytes + move_bytes + 1024 * 1024
    free = shutil.disk_usage(home).free
    return {"backup_bytes": backup_bytes, "move_bytes_upper_bound": move_bytes,
            "required_bytes_with_margin": required, "free_bytes": free,
            "sufficient": free >= required,
            "method": "logical bytes; conservative estimate, not a reservation"}


def progress(stage: str) -> None:
    # Keep stdout a machine-readable final report. No private contents here.
    print(json.dumps({"status": "progress", "stage": stage}), file=sys.stderr, flush=True)
