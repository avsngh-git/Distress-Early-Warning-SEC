"""Paths, config and small helpers shared by the download and staging steps."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
STAGED = ROOT / "data" / "staged"
MANIFESTS = ROOT / "manifests"


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text())


def quarters(start: str, end: str) -> list[str]:
    """All quarters from start to end inclusive, e.g. 2009q1 ... 2009q4."""

    def index(q: str) -> int:
        match = re.fullmatch(r"(\d{4})q([1-4])", q)
        if not match:
            raise ValueError(f"not a quarter: {q!r}")
        return int(match[1]) * 4 + int(match[2]) - 1

    return [f"{i // 4}q{i % 4 + 1}" for i in range(index(start), index(end) + 1)]


def kept_forms(config: dict) -> list[str]:
    """Configured forms plus their amendments."""
    return [f + suffix for f in config["forms"] for suffix in ("", "/A")]
