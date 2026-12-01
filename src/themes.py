"""Inductive themes: cluster what people say they needed, then let the LLM name each cluster.

The taxonomy (tagging.py) answers questions we already had. This step finds what we did not think to ask.
"""
from __future__ import annotations

import json

import numpy as np

import re

from .common import COMPANY, PROCESSED, THEMES, read_jsonl, update_runlog, write_jsonl
from .llm import embed

NAMING_PROMPT = PROCESSED / "themes_to_name.md"   # clusters written out for Claude (via Claude Code) to name
NAMES = PROCESSED / "themes_names.json"            # Claude's names, read back by apply_theme_names()
STEPS = ["Need arises", "UC considered", "UC chosen", "Booking fulfilled"]


def _phrases(rows: list[dict]) -> list[tuple[str, str]]:
    out = []
    for r in rows:
        if not r.get("relevant"):
            continue
        for field in ("unmet_need", "post_service_expectation"):
            v = r.get(field)
            if v and isinstance(v, str) and len(v) > 3:
                out.append((r["id"], f"{field.replace('_', ' ')}: {v}"))
    return out


def build_themes(rows: list[dict], log=print, k_range=range(5, 13)) -> list[dict]:
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score

    pairs = _phrases(rows)
    if len(pairs) < 30:
        log(f"  themes skipped: only {len(pairs)} need phrases (need 30+)")
        return []
    ids, texts = [p[0] for p in pairs], [p[1] for p in pairs]
    X = np.array(embed(texts))
    best = None
    for k in k_range:
        if k >= len(texts):
            break
        km = KMeans(n_clusters=k, n_init=10, random_state=42).fit(X)
        s = silhouette_score(X, km.labels_)
        if best is None or s > best[0]:
            best = (s, k, km)
    score, k, km = best
    log(f"  themes: {k} clusters (silhouette {score:.2f}) from {len(texts)} phrases")

    by_id = {r["id"]: r for r in rows}
    themes = []
    for c in range(k):
        idx = [i for i, lab in enumerate(km.labels_) if lab == c]
        dist = np.linalg.norm(X[idx] - km.cluster_centers_[c], axis=1)
        central = [idx[i] for i in np.argsort(dist)[:15]]
        member_ids = sorted({ids[i] for i in idx})
        quotes = [by_id[m]["evidence_quote"] for m in member_ids if by_id[m].get("evidence_quote")][:6]
        sources = sorted({by_id[m]["source"] for m in member_ids})
        themes.append({
            "theme_id": c, "name": f"Theme {c}", "description": "", "step": "", "size": len(idx),
            "item_ids": member_ids, "example_phrases": [texts[i] for i in central[:6]],
            "central_phrases": [texts[i] for i in central], "quotes": quotes, "sources": sources,
            "pattern": len(sources) >= 2,  # 2-source rule: a theme counts as a pattern only in 2+ independent sources
        })
    themes.sort(key=lambda t: -t["size"])
    # The clustering decides the groups; the model only names them. Names are written by Claude (Claude Code)
    # into themes_names.json from this prompt, then apply_theme_names() copies them in.
    NAMING_PROMPT.write_text(
        "For each cluster below, give a short plain-English name (max 8 words), a one-sentence description of the "
        "shared underlying need, and the business-metric step it most affects (one of " + ", ".join(STEPS) + "). "
        "Name only what the phrases say; do not merge or split clusters. Return JSON "
        "{\"<theme_id>\": {\"name\", \"description\", \"step\"}}.\n\n"
        + "\n\n".join(f"## theme_id {th['theme_id']} ({th['size']} phrases, sources: {', '.join(th['sources'])})\n"
                       + "\n".join(th["central_phrases"]) for th in themes), encoding="utf-8")
    THEMES.write_text(json.dumps({"silhouette": score, "k": k, "themes": themes}, indent=2, ensure_ascii=False),
                      encoding="utf-8")
    update_runlog("themes", {"phrases": len(texts), "k": k, "silhouette": round(float(score), 3)})
    return themes


def apply_theme_names(log=print) -> int:
    """Copy Claude's names into themes.json. A step outside the 4 allowed values is blanked."""
    data = load_themes()
    names = json.loads(NAMES.read_text(encoding="utf-8"))
    n = 0
    for th in data["themes"]:
        got = names.get(str(th["theme_id"]))
        if got:
            th["name"] = got.get("name", th["name"])[:80]
            th["description"] = got.get("description", "")
            th["step"] = got.get("step") if got.get("step") in STEPS else ""
            n += 1
    THEMES.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    update_runlog("themes", {"named_by": "claude-opus-5-5 via Claude Code (names only; clusters from KMeans)"})
    log(f"  named {n} of {len(data['themes'])} themes")
    return n


CLAIM_WORDS = ("repeat", "retention", "retain", "cohort", "frequency", "returning", "transacting consumer",
               "wallet", "habit", "recurring", "churn", "lifetime")  # "native"/NTV dropped: brand and revenue noise


def extract_company_claims(doc_items: list[dict], log=print) -> list[dict]:
    """Verbatim sentences on repeat use, retention, cohorts and frequency from UC's own documents.
    No model: sentences are cut from the text and kept only if they contain one of CLAIM_WORDS, so every
    claim is word-for-word by construction. Topic = the matched keyword."""
    claims, seen = [], set()
    for it in doc_items:
        for sent in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", it["text"])):
            low = sent.lower()
            hit = next((w for w in CLAIM_WORDS if w in low), None)
            if not hit or not 8 <= len(sent.split()) <= 60 or low in seen:
                continue
            seen.add(low)
            claims.append({"topic": hit, "quote": sent.strip(), "where": it.get("context", "")})
    write_jsonl(COMPANY, claims)
    update_runlog("company_docs", {"passages_scanned": len(doc_items), "claims_kept": len(claims)})
    log(f"  company claims kept: {len(claims)}")
    return claims


def load_themes() -> dict:
    return json.loads(THEMES.read_text(encoding="utf-8")) if THEMES.exists() else {"themes": []}


def load_company_claims() -> list[dict]:
    return read_jsonl(COMPANY)
