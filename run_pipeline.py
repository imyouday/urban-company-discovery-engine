"""Run the discovery engine stage by stage.

    python run_pipeline.py collect    # pull public data into data/raw/
    python run_pipeline.py prepare    # dedupe, drop noise, relevance filter -> data/processed/items.jsonl
    python run_pipeline.py tag        # local model tags every item against the taxonomy (resumable)
    python run_pipeline.py themes     # cluster stated needs into themes + extract claims from UC documents
    python run_pipeline.py golden     # create the 20-item golden set for you to label blind
    python run_pipeline.py evidence   # score the golden set and draft docs/evidence_log.md
    python run_pipeline.py all        # collect, prepare, tag, themes
"""
from __future__ import annotations

import re
import sys

from src import collectors
from src.common import ITEMS, RAW, load_config, read_jsonl, update_runlog, write_jsonl


def collect():
    cfg = load_config()["sources"]
    counts = {}
    steps = [
        ("playstore", lambda: collectors.collect_playstore(cfg["playstore"])),
        ("appstore", lambda: collectors.collect_appstore(cfg["appstore"])),
        ("reddit", lambda: collectors.collect_reddit(cfg["reddit"])),
        ("youtube", lambda: collectors.collect_youtube(cfg["youtube"])),
        ("manual", collectors.collect_manual),
        ("company_docs", collectors.collect_company_docs),
    ]
    for name, fn in steps:
        if not cfg.get(name, {}).get("enabled", True):
            continue
        print(f"collecting {name}")
        try:
            rows = fn()
        except Exception as e:
            print(f"  {name} failed: {e}")
            continue
        write_jsonl(RAW / f"{name}.jsonl", rows)
        counts[name] = len(rows)
    update_runlog("collect", counts)
    print(counts)


def _norm(t: str) -> str:
    return re.sub(r"\W+", " ", t.lower()).strip()


def prepare():
    keywords = [k.lower() for k in load_config()["relevance_keywords"]]
    rows, seen = [], set()
    for path in sorted(RAW.glob("*.jsonl")):
        if path.stem == "company_docs":
            continue  # handled separately in the themes step
        rows.extend(read_jsonl(path))
    total = len(rows)
    deduped = []
    for r in rows:
        key = _norm(r["title"] + " " + r["text"])[:300]
        if len(key) < 15 or key in seen:  # drop one-word reviews and duplicates
            continue
        seen.add(key)
        deduped.append(r)
    kept = [r for r in deduped
            if r["uc_specific"] or any(k in (r["title"] + " " + r["text"] + " " + r["context"]).lower() for k in keywords)]
    write_jsonl(ITEMS, kept)
    update_runlog("prepare", {"raw_total": total, "after_dedup": len(deduped), "after_relevance_filter": len(kept)})
    print(f"raw {total} -> deduped {len(deduped)} -> relevant by keyword {len(kept)}")


def tag():
    from src.tagging import tag_items
    tag_items(read_jsonl(ITEMS))


def themes():
    from src.analysis import load_tagged
    from src.themes import build_themes, extract_company_claims
    df = load_tagged()
    build_themes(df.to_dict("records"))
    docs = read_jsonl(RAW / "company_docs.jsonl")
    if docs:
        extract_company_claims(docs)


def postrules():
    """Apply the deterministic corrections to the tagged file (idempotent, no model involved)."""
    from src.common import TAGGED
    from src.postrules import apply_all, summarise

    rows = read_jsonl(TAGGED)
    backup = TAGGED.with_name("tagged_pre_rules.jsonl")
    if not backup.exists():
        write_jsonl(backup, rows)
    fixed = apply_all(rows)
    write_jsonl(TAGGED, fixed)
    update_runlog("postrules", summarise(rows, fixed))
    print(summarise(rows, fixed))


def holdout():
    from src.evaluate import HOLDOUT, build_holdout, score_holdout
    n = build_holdout()
    print(f"{n} items written to {HOLDOUT}. Label them from the text alone, then run `evidence`.")
    got = score_holdout()
    if got:
        print(f"holdout scored: {got['label_source']} {got['overall_agreement_%']}%")


def golden():
    from src.evaluate import BLIND, build_golden_set
    n = build_golden_set()
    print(f"{n} items written to {BLIND}. Label every human_ column without looking at the AI's tags.")


def evidence():
    from src.evaluate import write_evidence_log
    write_evidence_log()
    print("docs/evidence_log.md written")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "all":
        collect(); prepare(); tag(); themes()
    else:
        {"collect": collect, "prepare": prepare, "tag": tag, "themes": themes, "postrules": postrules,
         "golden": golden, "holdout": holdout, "evidence": evidence}[cmd]()
