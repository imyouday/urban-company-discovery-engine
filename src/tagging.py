"""Taxonomy, tagging prompt and batch tagger.

The taxonomy is written before any data is seen (deductive), so themes are not invented by the model.
Free-text fields (unmet_need, post_service_expectation) feed the inductive theme step.
"""
from __future__ import annotations

import json
import re
import time

from .common import TAGGED, load_config, read_jsonl, update_runlog, write_jsonl
from .llm import generate_json

TAXONOMY = {
    "category": ["ac", "cleaning", "pest_control", "plumbing", "electrical", "carpentry", "appliance_repair",
                 "water_purifier", "painting", "salon_spa", "other", "none"],
    "journey_stage": ["need_trigger", "choosing_provider", "booking", "service_day", "post_service",
                      "next_need", "general"],
    "repeat_signal": ["returned_to_uc", "did_not_return", "intends_to_return", "intends_not_to_return", "none"],
    "provider_used": ["uc", "local_handyman", "society_staff", "landlord", "referral_neighbour_or_whatsapp",
                      "family_or_friend", "diy", "brand_service_centre", "other_platform", "none"],
    "problem_framing": ["symptom", "service", "both", "none"],
    "knew_who_to_call": ["yes", "no", "unclear"],
    "reason_codes": ["price_perception", "quality_issue", "pro_no_show_or_delay", "trust_safety",
                     "small_job_mismatch", "slot_unavailable", "prefers_known_person", "local_is_faster",
                     "didnt_think_of_uc", "need_not_recurring", "landlord_handles", "good_experience",
                     "app_or_support_issue", "other"],
    "valence": ["negative", "neutral", "positive"],
    "household_cue": ["family_with_kids", "couple", "single_or_flatmates", "elderly", "renter", "owner", "unknown"],
    "acquisition_cue": ["search", "referral", "ad", "prior_user", "unknown"],
}

DEFINITIONS = """
Field definitions (pick exactly from the allowed values):
- relevant: true only if the text is about getting a home service done in India (repairs, cleaning, AC,
  pest control, appliances, salon at home and similar) or about Urban Company. Spam, unrelated rants and
  app-store one-word reviews with no content are false. Mark false for free redo and for posts that are not
  about getting a home service done in India. Keep warranty and refund disputes: the brief excludes those
  bookings from the business metric, not from discovery.
- mentions_uc: true if Urban Company, UrbanClap or "UC" (meaning the company) is mentioned or the text is a
  review of the Urban Company app.
- category: the service the text is mainly about.
- journey_stage: need_trigger (noticing something needs doing), choosing_provider (deciding who to use),
  booking (in-app booking, slots, payment), service_day (the visit itself), post_service (after the job:
  follow-up, warranty, what happens next), next_need (a later, different or repeat need), general.
- repeat_signal: did the writer book UC again, stop using it, or say they will or will not? "none" if not stated.
- provider_used: who actually did or will do the job, as stated.
- problem_framing: symptom = describes what is wrong ("tap dripping", "AC not cooling", "switch sparking");
  service = names the service or trade ("need a plumber", "booked AC service"); both; none.
- knew_who_to_call: did the writer know what kind of problem it was and who fixes it? "no" when they ask
  others what it is or who to call. "unclear" when the text does not say.
- reason_codes: zero or more reasons the writer gives for choosing, not choosing, returning or not returning.
  Only codes the text supports. small_job_mismatch = UC felt like too much for a small or quick job.
  didnt_think_of_uc = UC was not considered or remembered. need_not_recurring = the writer says the need
  will not come back, not merely that a service is unavailable. price_perception = the stated reason is
  price, value for money, or an extra/undisclosed charge. Delivery, refund, support and city-availability
  complaints are NOT price perception: use app_or_support_issue or other.
- post_service_expectation: in a few words, what the writer expected after the job was done, or null.
- unmet_need: in a few plain words, a need the writer has that nobody met, or null. Do not invent one.
- valence: the writer's overall tone.
- city: a city named or clearly implied, else "".
- household_cue / acquisition_cue: only if stated or clearly implied, else "unknown".
- evidence_quote: the shortest exact quote (max 25 words) from the text that supports the most important tag.
  It must be copied verbatim. Required and non-empty for every relevant item: copy the exact substring,
  including punctuation and the rupee sign. Never paraphrase. An empty quote is allowed only when relevant is false.
- confidence: 0 to 1, how sure you are about the tags overall.
"""

SYSTEM = (
    "You are a careful research analyst coding public posts about home services in India for a product "
    "discovery study. You label only what the text states or clearly implies. You never invent reasons, "
    "quotes or facts. Many posts are short, sarcastic, in Hinglish, or off-topic: mark them honestly."
)


def build_prompt(batch: list[dict]) -> str:
    allowed = json.dumps(TAXONOMY, indent=1)
    items = [{"id": it["id"], "source": it["source"], "context": it.get("context", "")[:200],
              "rating": it.get("rating"), "text": (it.get("title", "") + "\n" + it["text"]).strip()[:1500]}
             for it in batch]
    return (
        f"Allowed values:\n{allowed}\n{DEFINITIONS}\n"
        "Return a JSON object {\"items\": [...]} with one object per input item, in the same order, each with keys: id, relevant, "
        "mentions_uc, category, journey_stage, repeat_signal, provider_used, problem_framing, knew_who_to_call, "
        "reason_codes, post_service_expectation, unmet_need, valence, city, household_cue, acquisition_cue, "
        "evidence_quote, confidence.\n\nItems:\n" + json.dumps(items, ensure_ascii=False)
    )


def _verbatim_quote(item: dict, max_words: int = 25) -> str:
    """Deterministically lift a short verbatim substring from the source text."""
    text = (item.get("title", "") + " " + item.get("text", "")).strip()
    if not text:
        return ""
    for m in re.finditer(r"[^.!?।\n]+[.!?।]?", text):
        s = m.group().strip()
        if 5 <= len(s.split()) <= max_words:
            return s
    start, end = 0, None
    for i, m in enumerate(re.finditer(r"\S+", text)):
        if i == 0:
            start = m.start()
        if i == max_words - 1:
            end = m.end()
            break
    return text[start:end] if end else text


def _clean(tag: dict, item: dict) -> dict:
    """Force every field into the taxonomy and check the quote really is in the text."""
    out = dict(tag)
    for field, allowed in TAXONOMY.items():
        if field == "reason_codes":
            vals = tag.get(field) or []
            vals = vals if isinstance(vals, list) else [vals]
            out[field] = [v for v in vals if v in allowed]
        else:
            v = tag.get(field)
            out[field] = v if v in allowed else ("unknown" if "unknown" in allowed else allowed[-1])
    out["relevant"] = bool(tag.get("relevant"))
    out["mentions_uc"] = bool(tag.get("mentions_uc")) or item.get("uc_specific", False)
    quote = (tag.get("evidence_quote") or "").strip().strip('"')
    full = (item.get("title", "") + " " + item.get("text", "")).lower()
    if any(x in full for x in ("insta help", "instahelp", "instant help")):
        out["relevant"] = False
    out["quote_verified"] = bool(quote) and quote.lower() in full
    quote_source = "model"
    if not out["quote_verified"] and out["relevant"]:
        quote = _verbatim_quote(item)
        quote_source = "extracted"
        out["quote_verified"] = bool(quote) and quote.lower() in full
    if not out["quote_verified"]:
        out["evidence_quote"] = ""  # never show a quote that is not verbatim
    else:
        out["evidence_quote"] = quote
    out["quote_source"] = quote_source
    out["quote_missing"] = bool(out["relevant"]) and not out["quote_verified"]
    try:
        out["confidence"] = float(tag.get("confidence", 0))
    except (TypeError, ValueError):
        out["confidence"] = 0.0
    return out


def tag_items(items: list[dict], log=print, resume: bool = True) -> list[dict]:
    cfg = load_config()["llm"]
    done = {r["id"]: r for r in read_jsonl(TAGGED)} if resume else {}
    todo = [it for it in items if it["id"] not in done][: max(0, cfg["max_items_to_tag"] - len(done))]
    log(f"  tagging {len(todo)} new items ({len(done)} already tagged)")
    results = list(done.values())
    initial = len(done)
    failed = 0
    pace = cfg["seconds_between_calls"]
    for i in range(0, len(todo), cfg["batch_size"]):
        batch = todo[i:i + cfg["batch_size"]]
        by_id = {}
        for attempt in range(6):
            try:
                tags = _items(generate_json(build_prompt(batch), system=SYSTEM, retries=1))
                by_id = {t.get("id"): t for t in tags if isinstance(t, dict)}
                break
            except Exception as e:
                msg = str(e)
                m = re.search(r"429 rate limit:\s*(\d+)", msg)
                server_wait = int(m.group(1)) if m else 0
                wait = min(max(server_wait, pace * (2 ** attempt)), 900)
                log(f"  batch {i // cfg['batch_size']} attempt {attempt + 1} failed: {msg}; waiting {wait}s")
                time.sleep(wait)
                pace = min(pace * 1.3, 600)
        if not by_id:
            failed += len(batch)
            continue
        for it in batch:
            if it["id"] in by_id:
                results.append({**it, **_clean(by_id[it["id"]], it)})
        write_jsonl(TAGGED, results)  # save as we go so a crash loses nothing
        log(f"  tagged {len(results) - initial}/{len(todo)} (pace {pace:.0f}s)")
        time.sleep(pace)
        pace = max(cfg["seconds_between_calls"], pace * 0.9)
    update_runlog("tagging", {
        "tagged_total": len(results), "failed_this_run": failed,
        "relevant": sum(r["relevant"] for r in results),
        "quotes_verified_pct": round(100 * sum(r.get("quote_verified", False) for r in results)
                                      / max(1, sum(bool(r.get("relevant")) for r in results)), 1),
        "model": {"ollama": cfg.get("ollama_model"), "gemini": cfg.get("gemini_model")}.get(cfg["provider"], cfg["model"]),
    })
    return results


def tag_one(text: str, source: str = "live_test") -> dict:
    """Tag a single pasted text (used by the dashboard's 'try it' box)."""
    item = {"id": "live:1", "source": source, "context": "", "rating": None, "title": "", "text": text}
    live = load_config()["llm"].get("live_provider")
    tags = _items(generate_json(build_prompt([item]), system=SYSTEM, provider=live))
    return _clean(tags[0] if tags else {}, item)


def _items(res) -> list:
    """Accept {"items": [...]}, a bare list, or a single object."""
    if isinstance(res, dict):
        return res.get("items", [res] if "id" in res else [])
    return res if isinstance(res, list) else []
