"""Golden set: you label ~20 items by hand WITHOUT seeing the AI's tags, then the engine scores its agreement."""
from __future__ import annotations

import csv
import json

import pandas as pd

from .common import GOLDEN, ROOT, read_jsonl, read_runlog, TAGGED, update_runlog

FIELDS = ["relevant", "category", "need_segment", "journey_stage", "repeat_signal", "provider_used", "problem_framing",
          "knew_who_to_call", "reason_codes"]
BLIND = GOLDEN / "golden_set_to_label.csv"   # you fill this in
KEY = GOLDEN / "golden_ai_tags.json"         # the AI's tags, kept apart so you label blind
CORRECTIONS = GOLDEN / "corrections.csv"     # where you rejected or corrected AI output, and why


def build_golden_set(n: int = 20, seed: int = 7) -> int:
    rows = read_jsonl(TAGGED)
    df = pd.DataFrame(rows)
    # stratify: spread across sources, and include some items the AI marked irrelevant
    per_source = max(1, n // max(1, df["source"].nunique()))
    picks = pd.concat([g.sample(min(len(g), per_source), random_state=seed) for _, g in df.groupby("source")])
    if len(picks) < n:
        picks = pd.concat([picks, df.drop(picks.index).sample(min(n - len(picks), len(df) - len(picks)),
                                                              random_state=seed)])
    picks = picks.head(n)
    with open(BLIND, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "source", "text"] + [f"human_{c}" for c in FIELDS] + ["notes"])
        for _, r in picks.iterrows():
            w.writerow([r["id"], r["source"], (r.get("title", "") + " " + r["text"]).strip()[:1200]]
                       + [""] * len(FIELDS) + [""])
    KEY.write_text(json.dumps({r["id"]: {c: r[c] for c in FIELDS} for _, r in picks.iterrows()}, indent=1),
                   encoding="utf-8")
    if not CORRECTIONS.exists():
        CORRECTIONS.write_text("date,item_or_theme,ai_output,your_correction,why\n", encoding="utf-8")
    return len(picks)


def _norm(field, v):
    if field == "relevant":
        return str(v).strip().lower() in ("true", "1", "yes", "y")
    if field == "reason_codes":
        if isinstance(v, list):
            return frozenset(v)
        return frozenset(x.strip() for x in str(v).replace(",", ";").split(";") if x.strip())
    return str(v).strip().lower()


def score_golden() -> dict:
    from sklearn.metrics import cohen_kappa_score

    if not BLIND.exists() or not KEY.exists():
        return {}
    human = pd.read_csv(BLIND).fillna("")
    ai = json.loads(KEY.read_text(encoding="utf-8"))
    human = human[human[[f"human_{c}" for c in FIELDS]].astype(str).apply(lambda r: any(r.str.strip()), axis=1)]
    if human.empty:
        return {}
    per_field, disagreements = {}, []
    for c in FIELDS:
        h = [_norm(c, v) for v in human[f"human_{c}"]]
        a = [_norm(c, ai[i][c]) for i in human["id"]]
        if c == "reason_codes":  # set overlap (Jaccard), since there can be several codes
            sims = [len(x & y) / len(x | y) if (x | y) else 1.0 for x, y in zip(h, a)]
            per_field[c] = {"agreement_%": round(100 * sum(sims) / len(sims), 1), "kappa": None}
        else:
            agree = [x == y for x, y in zip(h, a)]
            try:
                kappa = round(float(cohen_kappa_score([str(x) for x in h], [str(y) for y in a])), 2)
            except Exception:
                kappa = None
            per_field[c] = {"agreement_%": round(100 * sum(agree) / len(agree), 1), "kappa": kappa}
        for (_, row), x, y in zip(human.iterrows(), h, a):
            if x != y:
                disagreements.append({"id": row["id"], "field": c,
                                      "you": ", ".join(sorted(x)) if isinstance(x, frozenset) else str(x),
                                      "ai": ", ".join(sorted(y)) if isinstance(y, frozenset) else str(y),
                                      "text": row["text"][:160], "notes": row.get("notes", "")})
    overall = round(sum(v["agreement_%"] for v in per_field.values()) / len(per_field), 1)
    result = {"labelled": len(human), "overall_agreement_%": overall, "per_field": per_field,
              "disagreements": disagreements}
    update_runlog("golden_set", {k: v for k, v in result.items() if k != "disagreements"})
    return result


def write_evidence_log() -> str:
    """Draft of the AI Evidence Log (deliverable), built from the run log, golden set and your corrections."""
    log, gold = read_runlog(), score_golden()
    lines = ["# AI Evidence Log: Urban Company discovery engine", "",
             "## 1. Sources and volume analysed", "", "| Stage | Count |", "| --- | --- |"]
    for src, n in (log.get("collect", {}) or {}).items():
        lines.append(f"| Collected: {src} | {n} |")
    for k in ("after_dedup", "after_relevance_filter"):
        if k in log.get("prepare", {}):
            lines.append(f"| {k.replace('_', ' ')} | {log['prepare'][k]} |")
    t = log.get("tagging", {})
    if t:
        lines += [f"| Tagged by {t.get('model')} | {t.get('tagged_total')} |",
                  f"| Judged relevant by the model | {t.get('relevant')} |",
                  f"| Evidence quotes verified verbatim | {t.get('quotes_verified_pct')}% |"]
    lines += ["", "## 2. Golden set (labelled by hand, blind to the AI's tags)", ""]
    if gold:
        lines += [f"{gold['labelled']} items labelled. Overall agreement: **{gold['overall_agreement_%']}%**.", "",
                  "| Field | Agreement | Cohen's kappa |", "| --- | --- | --- |"]
        for f, v in gold["per_field"].items():
            lines.append(f"| {f} | {v['agreement_%']}% | {v['kappa'] if v['kappa'] is not None else 'set overlap'} |")
        lines += ["", "Where it failed:", ""]
        for d in gold["disagreements"][:15]:
            lines.append(f"- {d['field']}: you said `{d['you']}`, AI said `{d['ai']}`. \"{d['text']}...\" {d['notes']}")
    else:
        lines.append("Not labelled yet. Run `python run_pipeline.py golden`, fill in the CSV, then rerun `evidence`.")
    lines += ["", "## 3. Where I rejected or corrected AI output", ""]
    if CORRECTIONS.exists():
        c = pd.read_csv(CORRECTIONS)
        for _, r in c.iterrows():
            lines.append(f"- **{r['item_or_theme']}** ({r['date']}): AI said {r['ai_output']}. "
                         f"I changed it to {r['your_correction']} because {r['why']}.")
    if not CORRECTIONS.exists() or pd.read_csv(CORRECTIONS).empty:
        lines.append("Add 2 to 3 rows to data/golden/corrections.csv as you review themes and tags.")
    lines += ["", "## 4. How bias was handled", "",
              "- Negativity bias: Play Store reviews pulled evenly per star and reweighted to the app's public rating "
              "histogram; every opportunity is also scored on non-negative posts only.",
              "- Silent non-returners: need moments in city communities that never mention UC are tracked as their "
              "own signal, and quiet leavers (stopped using UC without a complaint) are counted separately. Their "
              "absence from public data is covered by the interviews and survey."]
    md = "\n".join(lines)
    (ROOT / "docs" / "evidence_log.md").write_text(md, encoding="utf-8")
    return md
