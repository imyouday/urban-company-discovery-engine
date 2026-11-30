"""The dashboard must render on a fresh checkout, with no model server and no secrets."""
from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_dashboard_renders_without_exceptions():
    at = AppTest.from_file(str(APP), default_timeout=300).run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.tabs) == 6
    labels = [m.label for m in at.metric]
    assert "Tagged by AI" in labels
    assert any(lab.startswith("Agreement with") for lab in labels)
