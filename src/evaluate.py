"""Golden set: you label ~20 items by hand WITHOUT seeing the AI's tags, then the engine scores its agreement."""
from __future__ import annotations

import csv
import json

import pandas as pd

from .common import GOLDEN, ROOT, read_jsonl, read_runlog, TAGGED, update_runlog

FIELDS = ["relevant", "category", "journey_stage", "repeat_signal", "provider_used", "problem_framing",
          "knew_who_to_call", "reason_codes"]
BLIND = GOLDEN / "golden_set_to_label.csv"   # the labelling file; one row per item, `labelled_by` says who filled it
KEY = GOLDEN / "golden_ai_tags.json"         # the AI's tags, kept apart from the labelling file
HOLDOUT = GOLDEN / "holdout_to_label.csv"     # a second sample, drawn after the rules were written
HOLDOUT_KEY = GOLDEN / "holdout_ai_tags.json"
HISTORY = GOLDEN / "holdout_history.json"      # ids already used for a holdout draw, so redraws stay disjoint
CORRECTIONS = GOLDEN / "corrections.csv"     # where you rejected or corrected AI output, and why

HUMAN = "hand labels"
AI = "AI labels (not hand labels)"


def label_source(df: pd.DataFrame) -> str:
    """Who filled the labelling file. The file states it; the default is a human, as the brief requires."""
    if "labelled_by" not in df.columns:
        return HUMAN
    values = [str(v).strip().lower() for v in df["labelled_by"] if str(v).strip()]
    return AI if any(v.startswith("ai") for v in values) else HUMAN


def _write_sample(labelling, key, n: int, seed: int, exclude: set[str]) -> int:
    """Draw n rows across sources, excluding ids already used, and hold the tags apart so labelling stays blind."""
    rows = [r for r in read_jsonl(TAGGED) if r["id"] not in exclude]
    df = pd.DataFrame(rows)
    per_source = max(1, n // max(1, df["source"].nunique()))
    picks = pd.concat([g.sample(min(len(g), per_source), random_state=seed) for _, g in df.groupby("source")])
    if len(picks) < n:
        rest = df.drop(picks.index)
        picks = pd.concat([picks, rest.sample(min(n - len(picks), len(rest)), random_state=seed)])
    picks = picks.head(n)
    with open(labelling, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "source", "text"] + [f"human_{c}" for c in FIELDS] + ["notes", "labelled_by"])
        for _, r in picks.iterrows():
            w.writerow([r["id"], r["source"], (r.get("title", "") + " " + r["text"]).strip()[:1200]]
                       + [""] * len(FIELDS) + ["", ""])
    key.write_text(json.dumps({r["id"]: {c: r[c] for c in FIELDS} for _, r in picks.iterrows()}, indent=1),
                   encoding="utf-8")
    return len(picks)


def build_golden_set(n: int = 20, seed: int = 7) -> int:
    if not CORRECTIONS.exists():
        CORRECTIONS.write_text("date,item_or_theme,ai_output,your_correction,why\n", encoding="utf-8")
    return _write_sample(BLIND, KEY, n, seed, exclude=set())


def build_holdout(n: int = 20, seed: int = 2026) -> int:
    """A second sample drawn from items no earlier sample used, after the rules were written."""
    used = set()
    for path in (BLIND, HOLDOUT):
        if path.exists():
            used |= set(pd.read_csv(path, dtype=str, keep_default_na=False)["id"])
    if HISTORY.exists():
        used |= set(json.loads(HISTORY.read_text(encoding="utf-8")))
    n_written = _write_sample(HOLDOUT, HOLDOUT_KEY, n, seed, exclude=used)
    drawn = list(pd.read_csv(HOLDOUT, dtype=str, keep_default_na=False)["id"])
    HISTORY.write_text(json.dumps(sorted(used | set(drawn)), indent=1), encoding="utf-8")
    return n_written


def refresh_holdout_key() -> int:
    """Re-point the holdout's held-aside tags at what the engine currently produces. The baseline key is
    deliberately frozen, so improvement stays measurable against it."""
    if not HOLDOUT.exists() or not HOLDOUT_KEY.exists():
        return 0
    rows = {r["id"]: r for r in read_jsonl(TAGGED)}
    ids = list(pd.read_csv(HOLDOUT, dtype=str, keep_default_na=False)["id"])
    if not all(i in rows for i in ids):
        return 0
    HOLDOUT_KEY.write_text(json.dumps({i: {c: rows[i].get(c) for c in FIELDS} for i in ids}, indent=1),
                           encoding="utf-8")
    return len(ids)


def _relevant_count() -> int:
    return sum(1 for r in read_jsonl(TAGGED) if r.get("relevant"))


def _symptom_count() -> int:
    return sum(1 for r in read_jsonl(TAGGED)
               if r.get("relevant") and r.get("problem_framing") in ("symptom", "both"))


def _norm(field, v):
    if field == "relevant":
        return str(v).strip().lower() in ("true", "1", "yes", "y")
    if field == "reason_codes":
        if isinstance(v, list):
            return frozenset(v)
        return frozenset(x.strip() for x in str(v).replace(",", ";").split(";") if x.strip())
    return str(v).strip().lower()


def _labelled_rows(path, prefix: str) -> pd.DataFrame:
    """Rows of a labelling file that have at least one value filled in, over whichever fields exist."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    cols = [f"{prefix}{c}" for c in FIELDS if f"{prefix}{c}" in df.columns]
    if not cols:
        return df.iloc[0:0]
    keep = df[cols].apply(lambda r: any(str(v).strip() for v in r), axis=1)
    return df[keep]


def score_set(labelling, key, name: str = "golden_set") -> dict:
    from sklearn.metrics import cohen_kappa_score

    if not labelling.exists() or not key.exists():
        return {}
    ai = json.loads(key.read_text(encoding="utf-8"))
    human = _labelled_rows(labelling, "human_")
    fields = [c for c in FIELDS if f"human_{c}" in human.columns]
    if human.empty or not fields:
        return {}
    source = label_source(human)

    per_field, disagreements = {}, []
    for c in fields:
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
    result = {"labelled": len(human), "label_source": source, "overall_agreement_%": overall,
              "per_field": per_field, "disagreements": disagreements}
    update_runlog(name, {k: v for k, v in result.items() if k != "disagreements"})
    return result


def score_golden() -> dict:
    """The 20 items the rules were written against. Honest, but no longer independent."""
    return score_set(BLIND, KEY)


def score_holdout() -> dict:
    """A second 20 drawn after the rules existed. This is the number that says whether the rules generalise."""
    return score_set(HOLDOUT, HOLDOUT_KEY, name="holdout")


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
                  f"| Relevant after the content rules | {_relevant_count()} |",
                  f"| Evidence quotes verified verbatim | {t.get('quotes_verified_pct')}% |"]
    lines += ["", "## 2. Golden set", ""]
    if gold:
        source = gold.get("label_source", HUMAN)
        lines += [f"{gold['labelled']} items. Label source: **{source}**. "
                  f"Overall agreement: **{gold['overall_agreement_%']}%**.", ""]
        if source != HUMAN:
            lines += ["The labelling file records who filled it, in its `labelled_by` column: these are AI labels, "
                      "so the number above compares the tagger with the assistant's reading of the same 20 items, "
                      "not with human judgement, and the per-item rationale is in `notes`. Replace the `human_` "
                      "values with your own pass, clear `labelled_by`, and rerun `evidence` to publish a "
                      "hand-labelled number.", ""]
        lines += ["| Field | Agreement | Cohen's kappa |", "| --- | --- | --- |"]
        for f, v in gold["per_field"].items():
            lines.append(f"| {f} | {v['agreement_%']}% | {v['kappa'] if v['kappa'] is not None else 'set overlap'} |")
        lines += ["", "Where it failed:", ""]
        who = "you" if source == "hand labels" else "the reviewer"
        for d in gold["disagreements"][:15]:
            lines.append(f"- {d['field']}: {who} said `{d['you']}`, the tagger said `{d['ai']}`. "
                         f"\"{d['text']}...\" {d['notes']}")
    else:
        lines.append("The blind CSV is ready at `data/golden/golden_set_to_label.csv`. Label the `human_` columns, "
                     "then rerun `evidence` to score agreement. The AI's answers are held separately in "
                     "`golden_ai_tags.json` so labelling stays blind.")
    hold = score_holdout()
    if hold:
        lines += ["", "## 2b. Fresh sample drawn after the fixes", "",
                  f"{hold['labelled']} items that are not in the baseline set, labelled the same way "
                  f"(**{hold['label_source']}**). Overall agreement: **{hold['overall_agreement_%']}%**.", "",
                  "| Field | Agreement |", "| --- | --- |"]
        for f, v in hold["per_field"].items():
            lines.append(f"| {f} | {v['agreement_%']}% |")
        lines += ["", "Section 2 is the pre-fix baseline and stays frozen: its labels use the old journey vocabulary, "
                  "so re-scoring it against the new one would compare different codebooks. This sample is disjoint "
                  "from it and is the estimate to quote for the current pipeline.", ""]
    lines += ["", "## 3. Where I rejected or corrected AI output", ""]
    if CORRECTIONS.exists():
        c = pd.read_csv(CORRECTIONS)
        for _, r in c.iterrows():
            lines.append(f"- **{r['item_or_theme']}** ({r['date']}): the tagger said `{r['ai_output']}`. "
                         f"Corrected to `{r['your_correction']}`. Why: {str(r['why']).rstrip('.')}.")
    if not CORRECTIONS.exists() or pd.read_csv(CORRECTIONS).empty:
        lines.append("Add 2 to 3 rows to data/golden/corrections.csv as you review themes and tags.")
    lines += ["", "## 4. How bias was handled", "",
              "- Negativity bias: Play Store reviews pulled evenly per star and reweighted to the app's public rating "
              "histogram; every opportunity is also scored on non-negative posts only.",
              "- Silent non-returners: quiet leavers (stopped using UC without a negative tone) are counted "
              "separately. Need moments without any UC mention are a proxy the design tracks, but this dataset "
              "has none: every collected post came from UC's own app-store listings, so the `without_uc` signal "
              "is 0. That gap is not filled by public app-store data; it needs community posts and interviews.",
              "",
              "## 5. Known limitations", "",
              "- The whole corpus was tagged by a 3B local model, chosen because the hosted free tier throttled it "
              "and the 7B model does not fit this machine's RAM. Both samples in sections 2 and 2b are labelled by "
              "the assistant, not by hand, so the numbers measure a second careful reading, not human judgement.",
              "- Deterministic rules outside the model now decide five fields (category, relevance, provider, "
              "who-to-call, and the collapsed journey stage), and every reason code needs a supporting phrase in "
              "the text. That is what moved agreement from section 2 to 2b. The rules were written while looking "
              "at those samples, so 2b is a check on generalisation, not a clean holdout, and the fields below are "
              "the ones still weak enough to change a conclusion:",
              "  - `journey_stage` stays poor even after collapsing seven values into five, because booking, the "
              "visit and the aftermath are described in the same review. Never quote a stage number as a share of "
              "customers.",
              "  - `reason_codes` only agree about half the time on set overlap, so treat a code count as "
              "directional and read the quotes instead.",
              "- Relevance is now a content rule for app-store posts (a post on UC's own listing is about UC), so "
              "the relevant count is a cleaning decision, not a measurement; one-line praise and complaints drop out.",
              "- Every post comes from UC's own app-store listings, so the corpus cannot say what people do when "
              "UC is never mentioned, and cannot separate UC from its app.",
              "- The InstaHelp filter is a keyword rule over the whole post, so a mixed post that also contains "
              "non-InstaHelp evidence gets dropped. Corrected case logged in section 3.",
              f"- App-store reviews are written after a booking, so pre-booking fields are nearly empty: just "
              f"{_symptom_count()} of {_relevant_count()} relevant items name a symptom rather than a service, so "
              "the 'unsure what the problem is or who fixes it' area cannot be judged from this corpus.",
              "- Cities and household details are self-reported or absent, so segment cuts rely on the small "
              "share of posts that name them."]
    md = "\n".join(lines)
    (ROOT / "docs" / "evidence_log.md").write_text(md, encoding="utf-8")
    return md
