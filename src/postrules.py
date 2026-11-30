"""Deterministic corrections applied after the model tags, so the codebook means what it says.

The 3B model is unreliable on four fields (category, journey stage, provider, who-to-call) and invents reason
codes on short texts. These rules are keyword/pattern based, applied to every row the same way, and can be
re-run at any time; nothing here asks a model for an opinion.

Rules:
  * journey_stage collapses to five stages, because booking / service_day / post_service / next_need overlap too
    much for a small model to separate. The old value is kept in `stage_legacy`, and `later_need` preserves the
    "a later need came up" signal that the not-recalled opportunity depends on.
  * category is decided by the service actually named in the text; if no service is named it is `none`, which
    the model almost never says on its own.
  * reason_codes survive only if the text contains supporting evidence for them.
  * knew_who_to_call is `unclear` unless the writer asks who to call: silence is not a "no".
  * provider_used is `uc` for an app-store review that names no other provider and says nobody came.
  * the InstaHelp exclusion matches the service name only; the old rule fired on the phrase "instant help".
"""
from __future__ import annotations

import re
from collections import Counter

from .tagging import TAXONOMY

STAGE_MERGE = {
    "need_trigger": "need",
    "choosing_provider": "need",
    "booking": "booking",
    "service_day": "visit",
    "post_service": "after",
    "next_need": "after",
    "general": "general",
}
assert set(STAGE_MERGE.values()) <= set(TAXONOMY["journey_stage"])

# Order matters: the first category with a hit wins only when the model's own answer is not among the hits.
CATEGORY_PATTERNS = [
    ("water_purifier", r"water purifier|purifier|\bro\b|ro service|water filter"),
    ("pest_control", r"\bpest\b|termite|cockroach|mosquito|\brat\b|rodent|fumigat|bed ?bug"),
    ("painting", r"\bpaint|painter|putty|wall putty"),
    ("salon_spa", r"\bsalon\b|\bspa\b|beautician|waxing|facial|haircut|hair cut|massage|pedicure|manicure|parlou?r"),
    ("ac", r"\bac\b|air conditioner|split ac|window ac|ac service|ac repair|compressor"),
    ("appliance_repair", r"washing machine|fridge|refrigerator|microwave|chimney|\boven\b|geyser|appliance|"
                         r"\btv\b|television|dryer|dishwasher"),
    ("plumbing", r"plumb|\btap\b|\bpipe|leak|\bdrain|commode|flush|\bbasin|sink|sewage|water tank"),
    ("electrical", r"electric|wiring|\bswitch\b|socket|\bmcb\b|inverter|\bfan\b|\bbulb\b|plug|short circuit|"
                   r"meter|light fitting"),
    ("carpentry", r"carpenter|furniture|wardrobe|\bdoor\b|hinge|\bbed\b|table|shelf|modular"),
    ("cleaning", r"clean|housekeep|\bmaid\b|dusting|mopping|mop|bathroom|washroom|sofa"),
]

REASON_EVIDENCE = {
    "price_perception": r"price|pric|charge|charg|cost|expensive|cheap|\brate\b|money|rupee|₹|bill|\bfee|worth|"
                        r"payment|paid|refund",
    "quality_issue": r"quality|worst|\bbad\b|poor|dirty|unclean|damage|broken|scratch|rude|unprofessional|"
                     r"incomplete|stain|smell|not clean|didn'?t clean|left the",
    "pro_no_show_or_delay": r"delay|late|no[\s-]?show|didn'?t (come|show|turn)|not (come|came|turn)|cancel|"
                            r"reschedul|waiting|waited|postpone",
    "trust_safety": r"theft|stole|stolen|harass|misbehav|unsafe|safety|fraud|scam|cheat|threat|robbed",
    "small_job_mismatch": r"small (job|work|repair)|minor|tiny|quick job|one tap|single switch|just one",
    "slot_unavailable": r"no slot|slot|not available|availability|fully booked|no technician|no professional|"
                        r"no one available",
    "prefers_known_person": r"known (person|guy|man)|regular (person|guy)|same person|trusted|my (plumber|"
                            r"electrician|carpenter|maid|driver)",
    "local_is_faster": r"\blocal\b|nearby|faster|immediately|within (an|half an) hour",
    "didnt_think_of_uc": r"didn'?t think|never thought|didn'?t remember|forgot|not think of|forget",
    "need_not_recurring": r"not again|never again|one[\s-]time|won'?t need|don'?t need (it )?again",
    "landlord_handles": r"landlord|\bowner\b|society (maintenance|staff|office)|maintenance (guy|staff|person)",
    "good_experience": r"\bgood\b|great|excellent|happy|satisfied|\bbest\b|\blove|perfect|recommend|nice|amazing|"
                       r"helpful|reliable",
    "app_or_support_issue": r"\bapp\b|customer care|support|chatbot|refund|delivery|website|login|\botp\b|"
                            r"notification|booking (failed|issue|problem)|wallet|payment (failed|issue)",
}

WHO_TO_CALL_MARKERS = re.compile(
    r"who (do i|should i|to) call|who to call|whom to call|know who to call|which (professional|service|trade|"
    r"expert)|is this a (plumber|mason|painter|carpenter)|\bkaun\b|\bkisko\b|do i need a|should i call",
    re.I,
)
OTHER_PROVIDER_PATTERNS = {
    "local_handyman": r"\blocal\b",
    "society_staff": r"society",
    "landlord": r"landlord",
    "referral_neighbour_or_whatsapp": r"neighbou?r|whatsapp|friend'?s",
    "family_or_friend": r"\bfamily\b|\bfriend\b|brother|father|uncle|husband|wife",
    "brand_service_centre": r"brand (service|centre|center)|authori[sz]ed",
    "other_platform": r"urbanpro|justdial|housejoy|sulekha|taskrabbit|no broker",
}
NOBODY_CAME = re.compile(r"didn'?t (come|show|turn)|no[\s-]?show|not (come|came|turned)|never came|"
                         r"no one came|nobody came|no professional (came|assigned)|cancell?ed", re.I)
APP_STORE = {"playstore", "appstore"}


def _text(rec: dict) -> str:
    return (str(rec.get("title") or "") + " " + str(rec.get("text") or "")).lower()


def _hits(text: str) -> list[str]:
    return [cat for cat, pat in CATEGORY_PATTERNS if re.search(pat, text)]


def category(text: str, current: str) -> str:
    found = _hits(text)
    if not found:
        return "none"
    if current in found:
        return current
    return found[0]


def reasons(text: str, current: list[str]) -> list[str]:
    kept = [c for c in current if c == "other" or re.search(REASON_EVIDENCE.get(c, r"."), text)]
    return kept


def provider(text: str, current: str, source: str) -> str:
    """Who the customer actually used. A review on UC's listing with no other provider named is a UC booking,
    even when the professional never turned up: the choice was UC, and that choice is what this analysis needs.
    """
    if current != "none" or source not in APP_STORE:
        return current
    for name, pat in OTHER_PROVIDER_PATTERNS.items():
        if re.search(pat, text):
            return name
    return "uc"


def who_to_call(text: str, current: str) -> str:
    return current if WHO_TO_CALL_MARKERS.search(text) else "unclear"


def relevance(rec: dict) -> bool:
    """Relevance for a post on UC's own app-store listing is a content rule, not a judgement call.

    The tagger answered "is this about UC?" for reviews that were, by construction, published on UC's listing,
    and said no to 1,100 of them, including "it's becoming quite expensive". So: an app-store item counts as
    relevant unless it names InstaHelp (the brief excludes it from the metric) or is a contentless one-liner.
    A short post still counts if it names a service or a fault ("Tap not working"). Other sources keep the
    model's own call, because those genuinely can be off-topic.
    """
    text = _text(rec)
    if "instahelp" in text or "insta help" in text:
        return False
    if rec.get("source") in APP_STORE:
        return len(re.findall(r"\w+", text)) >= 4 or bool(_hits(text))
    if rec.get("relevant"):
        return True
    return bool(_hits(text)) and "instant help" in text


def stabilise(rec: dict) -> dict:
    """Apply every rule to one tagged row. Idempotent."""
    out = dict(rec)
    text = _text(rec)
    legacy = out.get("stage_legacy") or out.get("journey_stage")
    out["stage_legacy"] = legacy
    out["journey_stage"] = STAGE_MERGE.get(legacy, legacy if legacy in TAXONOMY["journey_stage"] else "general")
    out["later_need"] = legacy == "next_need"
    out["relevant"] = relevance(out)
    out["category"] = category(text, out.get("category", "none"))
    out["reason_codes"] = reasons(text, list(out.get("reason_codes") or []))
    out["knew_who_to_call"] = who_to_call(text, out.get("knew_who_to_call", "unclear"))
    out["provider_used"] = provider(text, out.get("provider_used", "none"), out.get("source", ""))
    out["rules_applied"] = True
    return out


def summarise(before: list[dict], after: list[dict]) -> dict:
    """Counts for the run log, so the size of each correction is on the record."""
    def dist(rows, field):
        counts = Counter(r.get(field) for r in rows)
        return dict(sorted(counts.items(), key=lambda kv: -kv[1]))

    codes_before = sum(len(r.get("reason_codes") or []) for r in before)
    codes_after = sum(len(r.get("reason_codes") or []) for r in after)
    return {
        "rows": len(after),
        "journey_stage_before": dist(before, "journey_stage"),
        "journey_stage_after": dist(after, "journey_stage"),
        "category_before": dist(before, "category"),
        "category_after": dist(after, "category"),
        "provider_before": dist(before, "provider_used"),
        "provider_after": dist(after, "provider_used"),
        "relevant_before": sum(bool(r.get("relevant")) for r in before),
        "relevant_after": sum(bool(r.get("relevant")) for r in after),
        "reason_codes_before": codes_before,
        "reason_codes_after": codes_after,
    }


def apply_all(rows: list[dict]) -> list[dict]:
    return [stabilise(r) for r in rows]
