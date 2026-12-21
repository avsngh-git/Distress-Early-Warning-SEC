"""Build the point-in-time panel with dbt, passing config.yaml's `panel` section as vars.

Usage: python -m src.panel.run [dbt command and arguments]   (default: build)
Output: data/marts/panel/panel.parquet, plus the working tables in data/marts/panel.duckdb.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from src.ingest.common import ROOT, load_config

DBT_DIR = ROOT / "dbt"
# The dbt installed in the same environment as this Python (the distress-ew conda env).
DBT = Path(sys.executable).parent / "dbt"


def dbt_vars(config: dict) -> dict:
    panel = config["panel"]
    labels = {k: str(v) if hasattr(v, "isoformat") else v
              for k, v in config.get("labels", {}).items()}
    return {**labels, **panel,
            "first_date": str(panel["first_date"]), "last_date": str(panel["last_date"])}


def main(args: list[str]) -> int:
    (ROOT / "data" / "marts" / "panel").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "tmp_duckdb").mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PROJECT_ROOT": str(ROOT), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    command = [
        str(DBT), *(args or ["build"]),
        "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR),
        "--vars", json.dumps(dbt_vars(load_config())),
    ]
    return subprocess.run(command, env=env, cwd=DBT_DIR).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
