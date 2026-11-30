"""Shared paths, config loading and small IO helpers."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Iterable

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"
MANUAL = DATA / "manual"
DOCS = DATA / "docs"
GOLDEN = DATA / "golden"

for _p in (RAW, PROCESSED, MANUAL, DOCS, GOLDEN):
    _p.mkdir(parents=True, exist_ok=True)

# Output files
ITEMS = PROCESSED / "items.jsonl"            # normalised, deduplicated, relevance-filtered
TAGGED = PROCESSED / "tagged.jsonl"          # items + LLM tags
THEMES = PROCESSED / "themes.json"           # inductive themes
COMPANY = PROCESSED / "company_claims.jsonl"  # claims extracted from UC documents
RUNLOG = PROCESSED / "run_log.json"          # volumes per stage, for the evidence log


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_secret(name: str) -> str | None:
    """Environment variable first, then Streamlit secrets if running inside Streamlit."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        import streamlit as st  # noqa: WPS433

        return st.secrets.get(name)  # type: ignore[attr-defined]
    except Exception:
        return None


def anon(author: str | None) -> str:
    """One-way hash so no usernames are stored."""
    if not author:
        return ""
    return hashlib.sha256(author.encode("utf-8")).hexdigest()[:12]


def item_id(source: str, native_id: str) -> str:
    return f"{source}:{hashlib.sha1(native_id.encode('utf-8')).hexdigest()[:16]}"


def write_jsonl(path: Path, rows: Iterable[dict]) -> int:
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
            n += 1
    return n


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def update_runlog(section: str, values: dict) -> None:
    log = json.loads(RUNLOG.read_text(encoding="utf-8")) if RUNLOG.exists() else {}
    log[section] = values
    RUNLOG.write_text(json.dumps(log, indent=2, default=str), encoding="utf-8")


def read_runlog() -> dict:
    return json.loads(RUNLOG.read_text(encoding="utf-8")) if RUNLOG.exists() else {}
