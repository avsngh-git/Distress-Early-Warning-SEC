"""Manifest of raw files: where each came from, when, its size and its SHA-256."""

import csv
import hashlib
import os
from pathlib import Path

FIELDS = ["path", "url", "downloaded_at", "last_modified", "bytes", "sha256"]


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class Manifest:
    def __init__(self, path: Path):
        self.path = path
        self.rows: dict[str, dict] = {}
        if path.exists():
            with path.open(newline="") as f:
                self.rows = {row["path"]: row for row in csv.DictReader(f)}

    def add(self, row: dict) -> None:
        self.rows[row["path"]] = {k: str(row[k]) for k in FIELDS}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", newline="") as f:
            writer = csv.DictWriter(f, FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(self.rows[k] for k in sorted(self.rows))
        os.replace(tmp, self.path)
