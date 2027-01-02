"""The Professional plan: its pages, and the preview before they lock.

Professional ($249 a month, one named user) is the plan for people who use
the dashboard in their job. It carries everything in Pro, plus the Desk
pages listed in PROFESSIONAL_PAGES.

Until the gate is switched on those pages are only starred: the sidebar
shows a ★ after the title, and a strip at the top of the page says it is
open to every subscriber until PREVIEW_ENDS. Nobody is locked out.

Switching the gate on is a deliberate step, not a date: set ENFORCED to True
below, or PROFESSIONAL_GATE = "on" in the secrets. From then a reader below
Professional gets the paywall instead of the page.

The list lives here, in code, because data/*.json is not in the repo and so
never reaches Streamlit Cloud.
"""

from __future__ import annotations

import os
from datetime import date
from typing import Optional

PLAN = "professional"
STAR = "★"
COLOUR = "#d7dee9"        # platinum, for the plan's label
STAR_COLOUR = "#facc15"

# Sidebar titles, exactly as they are written in dashboard/nav.py.
PROFESSIONAL_PAGES = (
    "Desk Monitor",
    "Meeting Pricing",
    "Swaps",
    "Futures Basis",
    "Rich / Cheap",
    "My Alerts",
)

PREVIEW_ENDS = date(2027, 1, 16)   # two weeks after the plan went on sale (2 Jan 2027)
ENFORCED = False                   # True locks the starred pages to Professional


def is_professional_page(title: str) -> bool:
    return title in PROFESSIONAL_PAGES


def starred(title: str) -> str:
    """The sidebar title, with a star if the page belongs to Professional."""
    return f"{title} {STAR}" if is_professional_page(title) else title


def preview_ends_label() -> str:
    return f"{PREVIEW_ENDS.day} {PREVIEW_ENDS:%B %Y}"


def price_usd() -> int:
    from dashboard.components.stripe_integration import TIER_CONFIG
    return TIER_CONFIG[PLAN]["price_usd"]


def gate_enforced() -> bool:
    """True once the starred pages are locked to Professional."""
    try:
        from dashboard.components.stripe_integration import _secret
        flag = _secret("PROFESSIONAL_GATE", "")
    except Exception:
        flag = os.getenv("PROFESSIONAL_GATE", "")
    flag = str(flag).strip().lower()
    if flag in ("on", "true", "1", "yes"):
        return True
    if flag in ("off", "false", "0", "no"):
        return False
    return ENFORCED


def reader_can_open() -> bool:
    """Whether the signed-in reader's plan covers a Professional page."""
    import streamlit as st
    from dashboard.components.tiers import tier_at_or_above
    if st.session_state.get("site_admin") or st.session_state.get("page_lock"):
        return True
    return tier_at_or_above(PLAN)


def marker_text(on_plan: bool, enforced: bool, today: Optional[date] = None) -> str:
    """What the strip at the top of a Professional page says."""
    if on_plan:
        return "Professional page. Included in your plan."
    price = f"${price_usd()} a month"
    if enforced:
        return f"Professional page, part of the Professional plan ({price})."
    if (today or date.today()) < PREVIEW_ENDS:
        return (f"Professional page. Open to every subscriber until "
                f"{preview_ends_label()}. After that it is part of the "
                f"Professional plan ({price}).")
    return (f"Professional page, part of the Professional plan ({price}). "
            "Open to every subscriber for now.")


def subscribe_link() -> str:
    """The Subscribe page with Professional picked, keeping the reader signed in."""
    try:
        from dashboard.state import auth_query_string
        qs = auth_query_string()
    except Exception:
        qs = ""
    return f"/Subscribe{qs}{'&' if qs else '?'}tier={PLAN}"


def _render_paywall(page_label: str) -> None:
    import streamlit as st
    price = price_usd()
    st.markdown(
        f"""
        <div style="background:linear-gradient(135deg,#141a26 0%,#232c3d 100%);
                    border:1px solid {COLOUR};border-radius:10px;
                    padding:32px 28px;margin:20px 0;text-align:center">
            <h2 style="color:{COLOUR};margin:0 0 8px;font-size:14px;
                       letter-spacing:2px;font-weight:700">
                <span style="color:{STAR_COLOUR}">{STAR}</span> PROFESSIONAL PLAN</h2>
            <h1 style="color:#e8eef9;margin:0 0 12px;font-size:28px;
                       font-weight:700">{page_label}</h1>
            <p style="color:#94a8c9;margin:0 auto 18px;max-width:520px;
                      line-height:1.55;font-size:15px">
                The Desk pages ({", ".join(PROFESSIONAL_PAGES)}) are part of
                the Professional plan: everything in Pro, for one named
                user, licensed for use in your job.</p>
            <a href="{subscribe_link()}" target="_self"
               style="display:inline-block;background:{COLOUR};color:#0a1628;
                      padding:11px 24px;border-radius:6px;text-decoration:none;
                      font-weight:700;font-size:14px">
                {STAR} Get Professional: ${price} a month
            </a>
            <p style="margin-top:14px">
                <a href="/Pricing" target="_self"
                   style="color:{COLOUR};font-size:12px;text-decoration:none">
                    See full tier comparison →
                </a>
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_professional_marker(current: str) -> bool:
    """Draw the ★ strip on a Professional page.

    Returns True when the page has to stop here: the gate is on and the
    reader's plan doesn't cover it (the paywall has been drawn instead).
    Does nothing, and returns False, on every other page.
    """
    if not is_professional_page(current):
        return False
    import streamlit as st
    from dashboard.components.tiers import current_user_tier

    enforced = gate_enforced()
    if enforced and not reader_can_open():
        _render_paywall(current)
        return True

    on_plan = current_user_tier() == PLAN
    link = ("" if on_plan else
            f' <a href="{subscribe_link()}" target="_self" style="color:{COLOUR};'
            'font-weight:700;text-decoration:none;white-space:nowrap">See the plan →</a>')
    st.markdown(
        f"""
        <div style="background:#141a26;border:1px solid #3a4558;
                    border-left:4px solid {STAR_COLOUR};border-radius:8px;
                    padding:9px 14px;margin:0 0 12px;font-size:13px;
                    color:#cbd5e1;line-height:1.5">
            <span style="color:{STAR_COLOUR};font-size:15px">{STAR}</span>
            {marker_text(on_plan, enforced)}{link}
        </div>
        """,
        unsafe_allow_html=True,
    )
    return False
