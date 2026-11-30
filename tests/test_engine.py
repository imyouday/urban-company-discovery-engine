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
