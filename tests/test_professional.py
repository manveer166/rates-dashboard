"""The Professional plan: its starred pages are real client pages, the preview locks nobody out, and the gate
(once it is switched on) keeps out every plan below Professional."""
import sys
from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard.components import professional as P  # noqa: E402
from dashboard.components import tiers  # noqa: E402
from dashboard.nav import ALL_PAGES, CLIENT  # noqa: E402


def test_every_starred_page_is_a_client_page_in_the_sidebar():
    by_title = {p.title: p for p in ALL_PAGES}
    assert len(set(P.PROFESSIONAL_PAGES)) == len(P.PROFESSIONAL_PAGES) == 6
    for title in P.PROFESSIONAL_PAGES:
        assert title in by_title, f"{title} is not a page in dashboard/nav.py"
        assert by_title[title].show == CLIENT
    assert P.starred("Swaps") == "Swaps ★"
    assert P.starred("Yield Curve") == "Yield Curve"


def test_each_starred_page_passes_its_own_title_to_the_header():
    # The strip is drawn by render_page_header(current=...), so the page has to name itself as the sidebar does.
    views = Path(__file__).resolve().parents[1] / "dashboard" / "views"
    by_title = {p.title: p for p in ALL_PAGES}
    for title in P.PROFESSIONAL_PAGES:
        src = (views.parent / by_title[title].file).read_text()
        assert f'render_page_header(current="{title}")' in src


def test_the_gate_is_off_until_it_is_switched_on(monkeypatch):
    monkeypatch.delenv("PROFESSIONAL_GATE", raising=False)
    assert P.ENFORCED is False and P.gate_enforced() is False
    monkeypatch.setenv("PROFESSIONAL_GATE", "on")
    assert P.gate_enforced() is True
    monkeypatch.setattr(P, "ENFORCED", True)
    monkeypatch.setenv("PROFESSIONAL_GATE", "off")
    assert P.gate_enforced() is False


def test_the_strip_says_what_is_true_on_the_day():
    before = P.marker_text(on_plan=False, enforced=False, today=date(2027, 1, 3))
    assert "16 January 2027" in before and "$249 a month" in before and "Open to every subscriber" in before
    after = P.marker_text(on_plan=False, enforced=False, today=P.PREVIEW_ENDS)
    assert "16 January" not in after and "for now" in after
    assert "Included in your plan" in P.marker_text(on_plan=True, enforced=True)
    assert "Open to" not in P.marker_text(on_plan=False, enforced=True)


def test_once_on_the_gate_keeps_out_every_plan_below_professional(monkeypatch):
    for tier, allowed in (("free", False), ("substack", False), ("pro", False), ("founding", False),
                          ("professional", True), ("admin", True)):
        monkeypatch.setattr(tiers, "current_user_tier", lambda t=tier: t)
        assert tiers.tier_at_or_above(P.PLAN) is allowed, tier


def test_other_pages_are_left_alone():
    assert P.render_professional_marker("Yield Curve") is False
    assert not P.is_professional_page("Pricing")
