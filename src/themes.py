"""Inductive themes: cluster what people say they needed, then let the LLM name each cluster.

The taxonomy (tagging.py) answers questions we already had. This step finds what we did not think to ask.
"""
from __future__ import annotations

import json

import numpy as np

from .common import COMPANY, THEMES, read_jsonl, update_runlog, write_jsonl
from .llm import embed, generate_json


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
        named = generate_json(
            "These phrases were extracted from public posts about home services in India. Give the group a short "
            "plain-English name (max 8 words), a one-sentence description of the shared underlying need, and the "
            "business-metric step it most affects: one of 'Need arises', 'UC considered', 'UC chosen', "
            "'Booking fulfilled'. Return JSON {name, description, step}.\n\nPhrases:\n"
            + "\n".join(texts[i] for i in central),
        )
        themes.append({
            "theme_id": c, "name": named.get("name", f"Theme {c}"), "description": named.get("description", ""),
            "step": named.get("step", ""), "size": len(idx), "item_ids": member_ids,
            "example_phrases": [texts[i] for i in central[:6]], "quotes": quotes,
            "sources": sorted({by_id[m]["source"] for m in member_ids}),
        })
    themes.sort(key=lambda t: -t["size"])
    THEMES.write_text(json.dumps({"silhouette": score, "k": k, "themes": themes}, indent=2, ensure_ascii=False),
                      encoding="utf-8")
    update_runlog("themes", {"phrases": len(texts), "k": k, "silhouette": round(float(score), 3)})
    return themes


def extract_company_claims(doc_items: list[dict], log=print) -> list[dict]:
    """Pull verbatim statements on repeat use, retention, category mix and frequency from UC's own documents."""
    claims = []
    for it in doc_items:
        t = it["text"].lower()
        if not any(w in t for w in ("repeat", "retention", "cohort", "frequency", "returning", "transacting",
                                     "category", "native", "net transaction value", "ntv", "consumer")):
            continue
        res = generate_json(
            "From this passage of an Urban Company shareholder letter or earnings call, list statements about "
            "repeat customers, retention, cohorts, purchase frequency, category mix or customer behaviour. Copy each "
            "statement verbatim (max 40 words) and give a 5-word topic. Return JSON {claims: [{topic, quote}]}. "
            "Return {claims: []} if there are none.\n\nPassage:\n" + it["text"][:3000]
        )
        for c in (res.get("claims") or []):
            q = (c.get("quote") or "").strip()
            if q and q.lower()[:60] in it["text"].lower():  # keep only verifiable quotes
                claims.append({"topic": c.get("topic", ""), "quote": q, "where": it["context"]})
    write_jsonl(COMPANY, claims)
    update_runlog("company_docs", {"passages_scanned": len(doc_items), "claims_kept": len(claims)})
    log(f"  company claims kept: {len(claims)}")
    return claims


def load_themes() -> dict:
    return json.loads(THEMES.read_text(encoding="utf-8")) if THEMES.exists() else {"themes": []}


def load_company_claims() -> list[dict]:
    return read_jsonl(COMPANY)
