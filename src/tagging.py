"""Taxonomy, tagging prompt and batch tagger.

The taxonomy is written before any data is seen (deductive), so themes are not invented by the model.
Free-text fields (unmet_need, post_service_expectation) feed the inductive theme step.
"""
from __future__ import annotations

import json
import time

from .common import TAGGED, load_config, read_jsonl, update_runlog, write_jsonl
from .llm import generate_json

TAXONOMY = {
    "category": ["home_cleaning_regular", "deep_cleaning", "salon_spa", "ac_service", "ac_repair",
                 "pest_control", "water_purifier", "plumbing", "electrical", "carpentry", "appliance_repair",
                 "waterproofing", "painting", "installation", "instahelp", "other", "none"],
    "journey_stage": ["need_trigger", "choosing_provider", "booking", "service_day", "post_service",
                      "next_need", "general"],
    "repeat_signal": ["returned_to_uc", "did_not_return", "intends_to_return", "intends_not_to_return", "none"],
    "provider_used": ["uc", "local_handyman", "society_staff", "landlord", "referral_neighbour_or_whatsapp",
                      "family_or_friend", "diy", "brand_service_centre", "other_platform", "none"],
    "problem_framing": ["symptom", "service", "both", "none"],
    "knew_who_to_call": ["yes", "no", "unclear"],
    "reason_codes": ["price_perception", "quality_issue", "pro_no_show_or_delay", "trust_safety",
                     "small_job_mismatch", "slot_unavailable", "prefers_known_person", "local_is_faster",
                     "didnt_think_of_uc", "need_not_recurring", "landlord_handles", "wants_same_pro_direct",
                     "good_experience",
                     "app_or_support_issue", "other"],
    "valence": ["negative", "neutral", "positive"],
    "household_cue": ["family_with_kids", "couple", "single_or_flatmates", "elderly", "renter", "owner", "unknown"],
    "acquisition_cue": ["search", "referral", "ad", "prior_user", "unknown"],
}

# Need segment = fixed lookup from the service (decided 2026-12-01). The model never picks the segment.
NEED_SEGMENT = {
    "home_cleaning_regular": "routine_care", "salon_spa": "routine_care",
    "ac_service": "planned_maintenance", "deep_cleaning": "planned_maintenance",
    "pest_control": "planned_maintenance", "water_purifier": "planned_maintenance",
    "ac_repair": "reactive_repairs", "plumbing": "reactive_repairs", "electrical": "reactive_repairs",
    "carpentry": "reactive_repairs", "appliance_repair": "reactive_repairs", "waterproofing": "reactive_repairs",
    "painting": "one_off", "installation": "one_off",
}  # instahelp, other, none -> "none" (InstaHelp is excluded from the metric)

DEFINITIONS = """
Field definitions (pick exactly from the allowed values):
- relevant: true only if the text is about getting a home service done in India (repairs, cleaning, AC,
  pest control, appliances, salon at home and similar) or about Urban Company. Spam, unrelated rants and
  app-store reviews of one or two generic words ("good", "nice app") are false. Any review that says
  something about the service, app, price, timing or staff is TRUE, including short praise ("punctual, good
  work") and a customer praising a named professional ("service was good by Monu"). Also false: posts written
  by service professionals about their own work (pay, treatment of partners, how to join UC as a professional).
- mentions_uc: true if Urban Company, UrbanClap or "UC" (meaning the company) is mentioned or the text is a
  review of the Urban Company app.
- category: the service the text is mainly about. ac_service = routine servicing/cleaning of an AC;
  ac_repair = AC not cooling, leaking, noise, gas refill, breakdown. home_cleaning_regular = routine
  cleaning/maid/bathroom-kitchen cleaning booked often; deep_cleaning = full-home or intensive one-time clean.
  installation = fitting a TV, fan, light, geyser, appliance. instahelp = UC's quick housekeeping (InstaHelp).
  waterproofing = wall/roof seepage, dampness, leaks through walls or ceilings.
  If several services appear, pick the one the writer's problem is about.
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
  didnt_think_of_uc = UC was not considered or remembered. need_not_recurring = no reason to book again.
  wants_same_pro_direct = wants to reach a professional directly, outside the app (asks for their number,
  books them privately), e.g. to avoid the platform's cost.
- post_service_expectation: in a few words, what the writer expected after the job was done, or null.
- unmet_need: in a few plain words, a need the writer has that nobody met, or null. Do not invent one.
- valence: the writer's overall tone.
- city: a city named or clearly implied, else "".
- household_cue / acquisition_cue: only if stated or clearly implied, else "unknown".
- evidence_quote: the shortest exact quote (max 25 words) from the text that supports the most important tag.
  It must be copied verbatim. Use "" if nothing is relevant.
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
    out["need_segment"] = NEED_SEGMENT.get(out["category"], "none")
    out["city"] = (tag.get("city") or "").strip() or item.get("city", "")  # keep the subreddit's city if none named
    out["relevant"] = bool(tag.get("relevant"))
    out["mentions_uc"] = bool(tag.get("mentions_uc")) or item.get("uc_specific", False)
    quote = (tag.get("evidence_quote") or "").strip().strip('"')
    full = (item.get("title", "") + " " + item.get("text", "")).lower()
    out["quote_verified"] = bool(quote) and quote.lower() in full
    if not out["quote_verified"]:
        out["evidence_quote"] = ""  # never show a quote that is not verbatim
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
    failed = 0
    for i in range(0, len(todo), cfg["batch_size"]):
        batch = todo[i:i + cfg["batch_size"]]
        try:
            tags = _items(generate_json(build_prompt(batch), system=SYSTEM))
            by_id = {t.get("id"): t for t in tags if isinstance(t, dict)}
        except Exception as e:
            log(f"  batch {i // cfg['batch_size']} failed: {e}")
            by_id, failed = {}, failed + len(batch)
        for it in batch:
            if it["id"] in by_id:
                results.append({**it, **_clean(by_id[it["id"]], it)})
        write_jsonl(TAGGED, results)  # save as we go so a crash loses nothing
        log(f"  tagged {min(i + cfg['batch_size'], len(todo))}/{len(todo)}")
        time.sleep(cfg["seconds_between_calls"])
    update_runlog("tagging", {
        "tagged_total": len(results), "failed_this_run": failed,
        "relevant": sum(r["relevant"] for r in results),
        "quotes_verified_pct": round(100 * sum(r.get("quote_verified", False) for r in results) / max(1, len(results)), 1),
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
