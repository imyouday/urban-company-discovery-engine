"""Tagging through Claude Code (Claude Opus 5.5 on a Claude Pro plan), with no API key.

Why: the API costs money and the local models were too slow or too weak on this laptop (decision log,
2026-12-01). So tagging is split into three steps, and only the middle one involves the model:

  1. export   writes batches of items into prompt files, using the SAME prompt as the API path
              (tagging.SYSTEM + tagging.build_prompt), so the instructions are identical either way.
  2. (model)  Claude Code reads each prompt file and writes the JSON answer next to it.
  3. import   runs every answer through tagging._clean(): values outside the taxonomy are forced back
              into it, need_segment is looked up from the service, and any quote that is not word-for-word
              in the post is deleted. The model's output is never trusted as-is.

Anyone with an Anthropic API key can redo step 2 automatically; the prompt files are kept as evidence.
"""
from __future__ import annotations

import json
import random

from .common import PROCESSED, TAGGED, read_jsonl, update_runlog, write_jsonl
from .tagging import SYSTEM, _clean, _items, build_prompt

BATCHES = PROCESSED / "cc_batches"
BATCH_SIZE = 10


def export(items: list[dict], n: int, sample: bool = False, seed: int = 42, batch_size: int = BATCH_SIZE) -> list[str]:
    """Write prompt files for the next n untagged items. sample=True draws a fixed random mix across sources."""
    BATCHES.mkdir(parents=True, exist_ok=True)
    done = {r["id"] for r in read_jsonl(TAGGED)} if TAGGED.exists() else set()
    pending = {p.name.split(".")[0] for p in BATCHES.glob("*.prompt.md")
               if not (BATCHES / p.name.replace(".prompt.md", ".imported")).exists()}
    queued = set()
    for name in pending:
        queued |= set(json.loads((BATCHES / f"{name}.ids.json").read_text(encoding="utf-8")))
    todo = [it for it in items if it["id"] not in done and it["id"] not in queued]
    if sample:
        todo = random.Random(seed).sample(todo, min(n, len(todo)))
    todo = todo[:n]
    start = len(list(BATCHES.glob("*.ids.json")))
    names = []
    for i in range(0, len(todo), batch_size):
        batch = todo[i:i + batch_size]
        name = f"b{start + i // batch_size + 1:04d}"
        (BATCHES / f"{name}.prompt.md").write_text(
            f"# SYSTEM\n{SYSTEM}\n\n# USER\n{build_prompt(batch)}\n", encoding="utf-8")
        (BATCHES / f"{name}.ids.json").write_text(json.dumps([it["id"] for it in batch]), encoding="utf-8")
        names.append(name)
    return names


def import_answers(items: list[dict], log=print) -> dict:
    """Validate every answered batch and append it to tagged.jsonl."""
    by_id = {it["id"]: it for it in items}
    results = read_jsonl(TAGGED) if TAGGED.exists() else []
    have = {r["id"] for r in results}
    stats = {"batches": 0, "tagged": 0, "missing_in_answer": 0, "unknown_ids": 0}
    for ans in sorted(BATCHES.glob("*.response.json")):
        name = ans.name.split(".")[0]
        marker = BATCHES / f"{name}.imported"
        if marker.exists():
            continue
        ids = json.loads((BATCHES / f"{name}.ids.json").read_text(encoding="utf-8"))
        tags = {t.get("id"): t for t in _items(json.loads(ans.read_text(encoding="utf-8"))) if isinstance(t, dict)}
        stats["unknown_ids"] += len(set(tags) - set(ids))
        for i in ids:
            if i not in tags:
                stats["missing_in_answer"] += 1
            elif i not in have and i in by_id:
                results.append({**by_id[i], **_clean(tags[i], by_id[i])})
                have.add(i)
                stats["tagged"] += 1
        marker.write_text("ok", encoding="utf-8")
        stats["batches"] += 1
    write_jsonl(TAGGED, results)
    update_runlog("tagging", {
        "tagged_total": len(results),
        "relevant": sum(r["relevant"] for r in results),
        "quotes_verified_pct": round(100 * sum(r.get("quote_verified", False) for r in results)
                                     / max(1, sum(bool(r.get("relevant")) for r in results)), 1),
        "model": "claude-opus-5-5 via Claude Code (Pro plan), validated by tagging._clean",
    })
    log(f"  imported {stats}")
    return stats
