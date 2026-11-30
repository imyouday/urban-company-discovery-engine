"""Fast checks on the pieces that would silently corrupt the analysis if they broke."""
from __future__ import annotations

import pandas as pd
import pytest

from src.common import load_config
from src.evaluate import _labelled_rows
from src.tagging import TAXONOMY, _clean, _verbatim_quote


def test_verbatim_quote_is_a_real_substring():
    item = {"title": "", "text": "The plumber came two hours late and did not fix the leak."}
    q = _verbatim_quote(item)
    assert q and q in item["text"]
    assert len(q.split()) <= 25


def test_clean_forces_values_into_the_taxonomy():
    item = {"title": "", "text": "Tap is dripping. Who do I call?", "id": "x", "source": "manual"}
    tag = _clean({"relevant": True, "category": "plumbing-ish", "journey_stage": "need_trigger",
                  "repeat_signal": "maybe", "provider_used": "none", "problem_framing": "symptom",
                  "knew_who_to_call": "no", "reason_codes": ["price_perception", "made_up_code"],
                  "evidence_quote": "Tap is dripping.", "confidence": "0.8"}, item)
    assert tag["category"] == TAXONOMY["category"][-1]
    assert tag["repeat_signal"] == "none"
    assert tag["reason_codes"] == ["price_perception"]
    assert tag["quote_verified"] is True
    assert tag["confidence"] == 0.8


def test_a_made_up_quote_is_replaced_with_a_verbatim_one():
    item = {"title": "", "text": "AC not cooling since last night.", "id": "y", "source": "manual"}
    tag = _clean({"relevant": True, "category": "ac", "journey_stage": "need_trigger",
                  "repeat_signal": "none", "provider_used": "none", "problem_framing": "symptom",
                  "knew_who_to_call": "unclear", "reason_codes": [],
                  "evidence_quote": "the compressor is dead", "confidence": 0.5}, item)
    assert tag["quote_source"] == "extracted"
    assert tag["quote_verified"] is True
    assert tag["evidence_quote"] in item["text"]


def test_instahelp_is_excluded_from_the_metric():
    item = {"title": "", "text": "InstaHelp is overrated but other services are fine.", "id": "z", "source": "manual"}
    assert _clean({"relevant": True}, item)["relevant"] is False


def test_labelled_rows_ignores_an_empty_labelling_file(tmp_path):
    path = tmp_path / "golden.csv"
    path.write_text("id,human_relevant,human_category\na,,\nb,true,cleaning\n", encoding="utf-8")
    rows = _labelled_rows(path, "human_")
    assert len(rows) == 1 and rows.iloc[0]["id"] == "b"


def test_every_opportunity_rule_is_a_valid_expression():
    from src.analysis import match

    row = pd.Series({"relevant": True, "provider_used": "uc", "reason_codes": ["price_perception"],
                     "journey_stage": "post_service", "problem_framing": "service",
                     "knew_who_to_call": "no", "post_service_expectation": "a follow-up call"})
    for area in load_config()["opportunity_areas"]:
        assert isinstance(match(area["rule"], row), bool)


def test_taxonomy_reason_codes_cover_the_configured_rules():
    rules = " ".join(a["rule"] for a in load_config()["opportunity_areas"])
    import re

    for code in re.findall(r"reason:([a-z_]+)", rules):
        assert code in TAXONOMY["reason_codes"], f"rule uses an undefined reason code: {code}"


# ---------------------------------------------------------------- post-rules
def _rec(text, source="playstore", **kw):
    base = {"id": "r", "source": source, "title": "", "text": text, "relevant": True}
    base.update(kw)
    return base


def test_stage_collapses_the_old_seven_values_into_five():
    from src.postrules import stabilise

    for legacy, expected in [("need_trigger", "need"), ("choosing_provider", "need"), ("service_day", "visit"),
                             ("post_service", "after"), ("next_need", "after")]:
        assert stabilise(_rec("x", journey_stage=legacy))["journey_stage"] == expected


def test_who_to_call_is_unclear_unless_the_text_asks():
    from src.postrules import who_to_call

    assert who_to_call("worst service ever", "no") == "unclear"
    assert who_to_call("tap is dripping, who do i call?", "no") == "no"
    assert who_to_call("should i call a plumber for this", "unclear") == "unclear"


def test_a_short_post_that_names_a_fault_stays_relevant():
    from src.postrules import relevance

    assert relevance(_rec("Tap not working")) is True          # short, but names the fault
    assert relevance(_rec("Excellent")) is False               # contentless one-liner
    assert relevance(_rec("Excellent app, very useful for me")) is True
    assert relevance(_rec("Instahelp is unavailable and the slots are late")) is False


def test_a_reason_code_without_supporting_text_is_dropped():
    from src.postrules import reasons

    assert reasons("good app, easy to use", ["didnt_think_of_uc"]) == []
    assert reasons("booked it, then i forgot and used a local guy", ["didnt_think_of_uc"]) == ["didnt_think_of_uc"]


def test_an_app_review_with_no_other_provider_is_attributed_to_uc():
    from src.postrules import provider

    assert provider("nobody came on the slot", "none", "playstore") == "uc"
    assert provider("called my local plumber instead", "none", "playstore") == "local_handyman"
    assert provider("nobody came on the slot", "none", "reddit") == "none"
