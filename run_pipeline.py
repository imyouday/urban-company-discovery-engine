"""Run the discovery engine stage by stage.

    python run_pipeline.py collect    # pull public data into data/raw/
    python run_pipeline.py prepare    # dedupe, drop noise, relevance filter -> data/processed/items.jsonl
    python run_pipeline.py tag        # Gemini tags every item against the taxonomy (resumable)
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


def collect(only: list[str] | None = None):
    """Collect every enabled source, or only the named ones (e.g. `collect reddit`)."""
    cfg = load_config()["sources"]
    counts = {}
    steps = [
        ("playstore", lambda: collectors.collect_playstore(cfg["playstore"])),
        ("appstore", lambda: collectors.collect_appstore(cfg["appstore"])),
        ("reddit", lambda: collectors.collect_reddit(
            cfg["reddit"], checkpoint=lambda rows: write_jsonl(RAW / "reddit.partial.jsonl", rows))),
        ("youtube", lambda: collectors.collect_youtube(cfg["youtube"])),
        ("manual", collectors.collect_manual),
        ("company_docs", collectors.collect_company_docs),
    ]
    for name, fn in steps:
        if not cfg.get(name, {}).get("enabled", True) or (only and name not in only):
            continue
        print(f"collecting {name}")
        try:
            rows = fn()
        except Exception as e:
            print(f"  {name} failed: {e}")
            continue
        write_jsonl(RAW / f"{name}.jsonl", rows)
        counts[name] = len(rows)
    if only:  # keep counts from earlier runs of the other sources
        from src.common import RUNLOG  # noqa: WPS433
        import json  # noqa: WPS433
        prev = json.loads(RUNLOG.read_text()).get("collect", {}) if RUNLOG.exists() else {}
        counts = {**prev, **counts}
    update_runlog("collect", counts)
    print(counts)


def _norm(t: str) -> str:
    return re.sub(r"\W+", " ", t.lower()).strip()


def prepare():
    keywords = [k.lower() for k in load_config()["relevance_keywords"]]
    rows, seen = [], set()
    for path in sorted(RAW.glob("*.jsonl")):
        if path.stem == "company_docs" or path.stem.endswith(".partial"):
            continue  # docs are handled in the themes step; .partial files are in-progress copies
        rows.extend(read_jsonl(path))
    total = len(rows)
    deduped = []
    for r in rows:
        key = _norm(r["title"] + " " + r["text"])[:300]
        if len(key) < 15 or key in seen:  # drop one-word reviews and duplicates
            continue
        seen.add(key)
        deduped.append(r)
    def relevant(r):
        # The post's OWN text must carry a keyword, or be a real comment (8+ words) under a matched video/search.
        # Matching on the video title alone let "nice video" through; the IPO video is about the stock, not services.
        if "IPO" in r.get("context", ""):
            return False
        own = any(k in (r["title"] + " " + r["text"]).lower() for k in keywords)
        via_context = any(k in r.get("context", "").lower() for k in keywords)
        return r["uc_specific"] or own or (via_context and len(r["text"].split()) >= 8)
    kept = [r for r in deduped if relevant(r)]
    write_jsonl(ITEMS, kept)
    update_runlog("prepare", {"raw_total": total, "after_dedup": len(deduped), "after_relevance_filter": len(kept)})
    print(f"raw {total} -> deduped {len(deduped)} -> relevant by keyword {len(kept)}")


def tag():
    from src.tagging import tag_items
    tag_items(read_jsonl(ITEMS))


def tag_export(args):
    """python run_pipeline.py tag-export 50 [sample] -> prompt files for Claude Code (see src/handoff_tagging.py)."""
    from src.handoff_tagging import export
    size = int(next((a.split("=")[1] for a in args if a.startswith("batch=")), 10))
    names = export(read_jsonl(ITEMS), int(args[0]) if args else 50, sample="sample" in args, batch_size=size)
    print(f"wrote {len(names)} batch prompts: {', '.join(names)}")


def tag_import():
    from src.handoff_tagging import import_answers
    import_answers(read_jsonl(ITEMS))


def themes():
    from src.analysis import load_tagged
    from src.themes import build_themes, extract_company_claims
    df = load_tagged()
    build_themes(df.to_dict("records"))
    docs = read_jsonl(RAW / "company_docs.jsonl")
    if docs:
        extract_company_claims(docs)


def themes_name():
    from src.themes import apply_theme_names
    apply_theme_names()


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
    if cmd == "collect":
        collect(sys.argv[2:] or None)
    elif cmd == "tag-export":
        tag_export(sys.argv[2:])
    elif cmd == "tag-import":
        tag_import()
    elif cmd == "all":
        collect(); prepare(); tag(); themes()
    else:
        {"collect": collect, "prepare": prepare, "tag": tag, "themes": themes,
         "themes-name": themes_name, "golden": golden, "evidence": evidence}[cmd]()
