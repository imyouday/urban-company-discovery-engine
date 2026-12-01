"""Weighting for bias, opportunity scoring and segment comparison."""
from __future__ import annotations

import re

import pandas as pd

from .common import TAGGED, load_config, read_jsonl

INFORMAL = {"local_handyman", "society_staff", "referral_neighbour_or_whatsapp", "family_or_friend"}
LEFT = {"did_not_return", "intends_not_to_return"}


def load_tagged() -> pd.DataFrame:
    rows = read_jsonl(TAGGED)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["reason_codes"] = df["reason_codes"].apply(lambda v: v if isinstance(v, list) else [])
    return df


# ------------------------------------------------------------------ bias weights
def add_weights(df: pd.DataFrame) -> pd.DataFrame:
    """Bias 1 (negativity): Play Store reviews are pulled evenly per star, then reweighted to the app's public
    rating histogram, so 1-star reviews count as often as they really occur among all raters.
    Other sources keep weight 1; their negativity is handled by the 'non-negative' view in score_opportunities."""
    df = df.copy()
    df["weight"] = 1.0
    target = load_config().get("playstore_rating_distribution") or {}
    target = {int(k): v for k, v in target.items() if v is not None}
    ps = df["source"].eq("playstore") & df["rating"].notna()
    if target and ps.any():
        sample = df.loc[ps, "rating"].astype(int).value_counts(normalize=True)
        total = sum(target.values())
        w = {s: (target.get(s, 0) / total) / sample[s] for s in sample.index if sample[s] > 0}
        df.loc[ps, "weight"] = df.loc[ps, "rating"].astype(int).map(w).fillna(1.0)
        df.loc[ps, "weight"] = df.loc[ps, "weight"] / df.loc[ps, "weight"].mean()
    return df


def bias_panel(df: pd.DataFrame) -> dict:
    rel = df[df["relevant"]]
    need_moments = rel[rel["journey_stage"].isin(["need_trigger", "choosing_provider", "next_need"])]
    no_uc = need_moments[~need_moments["mentions_uc"]]
    quiet_leavers = rel[rel["repeat_signal"].isin(LEFT) & rel["valence"].ne("negative")]
    return {
        "valence_by_source": pd.crosstab(rel["source"], rel["valence"], normalize="index").round(2),
        "need_moments": len(need_moments),
        "need_moments_without_uc": len(no_uc),
        "need_moments_without_uc_providers": no_uc["provider_used"].value_counts(),
        "quiet_leavers": len(quiet_leavers),
        "quiet_leavers_reasons": quiet_leavers.explode("reason_codes")["reason_codes"].value_counts(),
    }


# ------------------------------------------------------------------ rules
def _predicate(token: str, r: pd.Series) -> bool:
    if token == "provider_not_uc":
        return r["provider_used"] not in ("uc", "none")
    if token == "provider_informal":
        return r["provider_used"] in INFORMAL
    if token == "expectation_present":
        v = r.get("post_service_expectation")
        return isinstance(v, str) and bool(v.strip())  # NaN/None are truthy floats/objects; count text only
    key, _, val = token.partition(":")
    if key == "reason":
        return val in r["reason_codes"]
    if key == "stage":
        return r["journey_stage"] == val
    if key == "provider":
        return r["provider_used"] == val
    if key == "framing":
        return r["problem_framing"] in (val, "both")
    if key == "knew":
        return r["knew_who_to_call"] == val
    raise ValueError(f"unknown rule token: {token}")


def match(rule: str, r: pd.Series) -> bool:
    expr = re.sub(r"[A-Za-z_]+(?::[A-Za-z_]+)?",
                  lambda m: m.group(0) if m.group(0) in ("AND", "OR", "NOT")
                  else str(_predicate(m.group(0), r)), rule)
    expr = expr.replace("AND", "and").replace("OR", "or").replace("NOT", "not")
    return bool(eval(expr, {"__builtins__": {}}, {}))  # expr only holds True/False/and/or/not/()


def tag_opportunities(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for area in load_config()["opportunity_areas"]:
        df[f"opp_{area['id']}"] = df.apply(lambda r, a=area: bool(r["relevant"]) and match(a["rule"], r), axis=1)
    return df


# ------------------------------------------------------------------ scoring
def score_opportunities(df: pd.DataFrame) -> pd.DataFrame:
    """Score = reach x link to not returning x influence x confidence.

    reach: weighted share of relevant items, averaged between all items and non-negative items only, so a theme
           that only shows up in angry posts does not dominate (bias 1), and themes that appear "even when nothing
           went wrong" get credit.
    return_link: among matched items that say anything about coming back or about a later need, the share that
           did not come back or used someone else (Laplace-smoothed, so tiny counts do not swing to 0 or 1).
    influence: from config, 0 for areas outside the solution space (price, professionals).
    confidence: how many independent sources show it (3+ = full) x the model's mean confidence on those items.
    """
    rel = df[df["relevant"]]
    nonneg = rel[rel["valence"].ne("negative")]
    out = []
    for a in load_config()["opportunity_areas"]:
        col = f"opp_{a['id']}"
        m = rel[rel[col]]
        reach_all = (m["weight"].sum() / rel["weight"].sum()) if len(rel) else 0
        reach_nonneg = (nonneg.loc[nonneg[col], "weight"].sum() / nonneg["weight"].sum()) if len(nonneg) else 0
        signal = m[m["repeat_signal"].ne("none") | m["journey_stage"].eq("next_need")]
        left = signal["repeat_signal"].isin(LEFT) | (
            signal["journey_stage"].eq("next_need") & ~signal["provider_used"].isin(["uc", "none"]))
        return_link = (left.sum() + 1) / (len(signal) + 2)
        n_sources = m["source"].nunique()
        confidence = min(1.0, n_sources / 3) * (m["confidence"].mean() if len(m) else 0)
        reach = (reach_all + reach_nonneg) / 2
        score = 100 * reach * return_link * a["influence"] * confidence
        out.append({
            "area": a["name"], "step": a["step"], "items": int(len(m)), "sources": int(n_sources),
            "reach_all_%": round(100 * reach_all, 1), "reach_non_negative_%": round(100 * reach_nonneg, 1),
            "return_link": round(return_link, 2), "influence": a["influence"], "confidence": round(confidence, 2),
            "score": round(score, 2), "excluded": a.get("excluded_reason", ""), "id": a["id"],
        })
    return pd.DataFrame(out).sort_values("score", ascending=False).reset_index(drop=True)


def segment_table(df: pd.DataFrame, by: str, min_n: int = 15) -> pd.DataFrame:
    rel = df[df["relevant"] & df[by].notna() & ~df[by].isin(["", "unknown", "none"])]
    cols = [c for c in df.columns if c.startswith("opp_")]
    if rel.empty:
        return pd.DataFrame()
    g = rel.groupby(by)
    tbl = (g[cols].mean() * 100).round(1)
    tbl.columns = [c[4:] for c in cols]
    tbl.insert(0, "n", g.size())
    return tbl[tbl["n"] >= min_n].sort_values("n", ascending=False)


def returners_vs_leavers(df: pd.DataFrame) -> pd.DataFrame:
    rel = df[df["relevant"]].copy()
    rel["group"] = rel["repeat_signal"].map(lambda s: "returned or will" if s in ("returned_to_uc", "intends_to_return")
                                            else "left or will" if s in LEFT else None)
    rel = rel.dropna(subset=["group"])
    if rel.empty:
        return pd.DataFrame()
    reasons = rel.explode("reason_codes").dropna(subset=["reason_codes"]).reset_index(drop=True)
    return (pd.crosstab(reasons["reason_codes"], reasons["group"], normalize="columns") * 100).round(1)


SEGMENTS = ["routine_care", "planned_maintenance", "reactive_repairs", "one_off"]


def score_by_segment(df: pd.DataFrame) -> pd.DataFrame:
    """Opportunity scores computed separately inside each of the 4 need segments (the decided segmentation).
    Posts with no service named (need_segment 'none') are left out. Read with n: small segments are noisy."""
    rows = []
    for seg in SEGMENTS:
        sub = df[df["need_segment"].eq(seg)]
        if sub["relevant"].sum() == 0:
            continue
        sc = score_opportunities(sub).set_index("area")["score"]
        sc.name = f"{seg} (n={int(sub['relevant'].sum())})"
        rows.append(sc)
    return pd.concat(rows, axis=1).fillna(0) if rows else pd.DataFrame()


# ------------------------------------------------------------------ keyless "try it"
_index = None


def similar_posts(text: str, df: pd.DataFrame, k: int = 5) -> pd.DataFrame:
    """The k most similar tagged posts by character n-gram overlap (TF-IDF). No model and no key: it shows how the
    engine tagged the closest real posts. Character n-grams cope with typos and Hinglish spellings."""
    global _index
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import linear_kernel
    rel = df[df["relevant"]].reset_index(drop=True)
    docs = (rel["title"].fillna("") + " " + rel["text"].fillna("")).tolist()
    if _index is None or _index[0] != len(docs):
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True)
        _index = (len(docs), vec, vec.fit_transform(docs))
    _, vec, mat = _index
    sims = linear_kernel(vec.transform([text]), mat).ravel()
    top = sims.argsort()[::-1][:k]
    out = rel.iloc[top].copy()
    out["similarity"] = sims[top].round(2)
    return out
