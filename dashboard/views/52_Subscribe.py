"""Page 52 — Subscribe (public).

Stripe Checkout for the rates dashboard: Founding ($49 a month, first 100,
locked for 10 years), Pro ($99 a month) and Professional ($249 a month, for
use at work). Corporate licences (£1,000 a month) are arranged with the
rates team. The newsletter is a separate subscription on Substack, linked
from here.

After payment Stripe sends the reader to /?stripe_session=cs_xxx;
dashboard/state.py verifies it, signs them in and emails their sign-in link.

No auth required. Anyone can reach this page from a post, an email or the
sign-in screen.
"""

from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import html
from urllib.parse import urlencode

import streamlit as st

from dashboard.components.professional import (
    PROFESSIONAL_PAGES, STAR, gate_enforced, preview_ends_label,
)
from dashboard.components.stripe_integration import (
    CORPORATE_PRICE_LABEL, RATES_TEAM_EMAIL, SUBSTACK_SIGNUP_URL, TIER_CONFIG,
    create_checkout_session, founding_available, founding_seats_taken,
    stripe_configured,
)

st.set_page_config(page_title="Subscribe", page_icon="💎", layout="centered")

# Shared styling, and a way back for people who arrived from the sign-in screen.
from dashboard.components.header import inject_global_css
inject_global_css()
st.page_link(
    "views/00_Home.py",
    label=("Back to the dashboard" if st.session_state.get("site_authenticated")
           else "Back to sign in"),
    icon=":material/arrow_back:",
)

st.title("Subscribe to the Macro Manv Rates Dashboard")
st.markdown(
    '<p style="color:#94a8c9;font-size:15px;margin-top:-4px;">'
    "Research-grade rates RV analytics: the Trade Scanner, Trade Builder, "
    "Backtester, Regime detector, PCA Backtest and Vol Surface, on top of "
    "every free and semi-pro page. The newsletter is a separate subscription "
    "on Substack."
    "</p>",
    unsafe_allow_html=True,
)
st.divider()

_configured = stripe_configured()
_founding_open = founding_available() if _configured else True
_founding_cfg = TIER_CONFIG["founding"]
_pro_cfg = TIER_CONFIG["pro"]
_prof_cfg = TIER_CONFIG["professional"]
_desk_pages = ", ".join(PROFESSIONAL_PAGES[:-1]) + " and " + PROFESSIONAL_PAGES[-1]
_desk_note = ("" if gate_enforced() else
              f"{STAR} The Desk pages are open to every subscriber until "
              f"{preview_ends_label()}.")
_corporate_mailto = (f"mailto:{RATES_TEAM_EMAIL}?"
                     + urlencode({"subject": "Macro Manv corporate licence"}))


def _card(*, colour: str, bg: str, label: str, price: str, per: str,
          body: str, footer: str = "") -> str:
    return f"""
        <div style="background:{bg};border-left:4px solid {colour};
                    padding:16px 18px;border-radius:8px;height:100%;">
          <div style="color:{colour};font-size:11px;letter-spacing:1.5px;
                      font-weight:700;margin-bottom:6px">{label}</div>
          <div style="color:#e8eef9;font-size:30px;font-weight:700;
                      margin:6px 0">{price}<span style="font-size:13px;
                      color:#94a8c9">&nbsp;{per}</span></div>
          <div style="color:#94a8c9;font-size:12px;line-height:1.5">{body}</div>
          {footer}
        </div>
    """


# ── The four ways in ─────────────────────────────────────────────────────
# Personal plans on the first row, plans for work on the second.
col_found, col_pro = st.columns(2)

with col_found:
    if _founding_open:
        _seats = ""
        if _configured:
            _left = _founding_cfg["limit"] - founding_seats_taken()
            _seats = (f"<div style='color:#a78bfa;font-size:11px;margin-top:10px'>"
                      f"{_left} of {_founding_cfg['limit']} seats left</div>")
        st.markdown(_card(
            colour="#a78bfa", bg="#1a3056",
            label="🔒 FOUNDING · FIRST 100",
            price=f"${_founding_cfg['price_usd']}", per="/ month",
            body=("Everything in Pro, locked at $49 a month for <b>10 years</b> "
                  "while your subscription stays active. When the 100 seats "
                  "go, so does this rate."),
            footer=_seats,
        ), unsafe_allow_html=True)
    else:
        st.markdown(_card(
            colour="#6a7e9e", bg="#122340",
            label="🔒 FOUNDING · SOLD OUT",
            price=f"${_founding_cfg['price_usd']}", per="/ month",
            body="All 100 Founding seats are taken. Pro is open.",
        ), unsafe_allow_html=True)

with col_pro:
    st.markdown(_card(
        colour="#4fc3f7", bg="#0e1f3a",
        label="⚡ PRO",
        price=f"${_pro_cfg['price_usd']}", per="/ month",
        body=("The full Pro dashboard: Scanner, Trade Builder, Backtester, "
              "Regime, PCA Backtest, Vol Surface, plus every semi-pro page. "
              "For personal use. Monthly, cancel any time."),
    ), unsafe_allow_html=True)

st.write("")
col_prof, col_corp = st.columns(2)

with col_prof:
    st.markdown(_card(
        colour="#d7dee9", bg="#141a26",
        label=f"{STAR} PROFESSIONAL · FOR USE AT WORK",
        price=f"${_prof_cfg['price_usd']}", per="/ month",
        body=("For one named user who uses the dashboard in their job, for "
              "an employer or for clients. Everything in Pro, plus the "
              f"{STAR} Desk pages: {_desk_pages}. Company invoice on "
              "request and priority replies from the rates team."),
        footer=(f"<div style='color:#facc15;font-size:11px;margin-top:10px'>"
                f"{_desk_note}</div>" if _desk_note else ""),
    ), unsafe_allow_html=True)

with col_corp:
    st.markdown(_card(
        colour="#fbbf24", bg="#1a1106",
        label="🏛️ CORPORATE LICENCE",
        price=CORPORATE_PRICE_LABEL, per="/ month",
        body=("Dashboard access for a desk or a firm, set up and billed "
              "directly with the rates team."),
        footer=(f"<div style='margin-top:10px'><a href='{_corporate_mailto}' "
                "style='color:#fbbf24;font-size:12px;font-weight:700;"
                "text-decoration:none'>Reach out →</a></div>"),
    ), unsafe_allow_html=True)

st.write("")

# ── The newsletter is its own subscription ───────────────────────────────
nl_text, nl_btn = st.columns([3, 1.4])
with nl_text:
    st.markdown(
        "📨 **The Macro Manv newsletter** is a separate subscription, "
        "free or paid, on Substack."
    )
with nl_btn:
    st.link_button(
        "Sign up on Substack",
        SUBSTACK_SIGNUP_URL + "?" + urlencode({
            "utm_source": "dashboard", "utm_medium": "subscribe_page",
            "utm_campaign": "newsletter"}),
        use_container_width=True,
    )

st.divider()


# ── Checkout ─────────────────────────────────────────────────────────────
if not _configured:
    st.info(
        "💳 **Card checkout isn't switched on yet.** Email "
        f"**{RATES_TEAM_EMAIL}** and we'll set you up directly."
    )
    if st.session_state.get("site_admin"):
        st.caption("Admin: add `STRIPE_SECRET_KEY` to the Streamlit Cloud secrets.")
else:
    st.subheader("Pick your plan")
    _options = (["founding"] if _founding_open else []) + ["pro", "professional"]
    _labels = {
        "founding":     "🔒 Founding — $49 a month, locked for 10 years",
        "pro":          "⚡ Pro — $99 a month",
        "professional": f"{STAR} Professional — $249 a month, for use at work",
    }
    _default = "founding" if _founding_open else "pro"
    try:
        _qp_tier = str(st.query_params.get("tier", "")).lower().strip()
        if _qp_tier in _options:
            _default = _qp_tier
    except Exception:
        pass

    tier = st.radio(
        "Select plan",
        options=_options,
        index=_options.index(_default),
        format_func=lambda t: _labels.get(t, t),
        horizontal=len(_options) == 2,
        label_visibility="collapsed",
    )
    st.caption("Founding and Pro are personal plans for one named user. If you "
               "use the dashboard in your job, for an employer or for "
               "clients, the plan is Professional.")

    st.write("")
    st.subheader("Your email")
    email = st.text_input(
        "Email",
        placeholder="you@example.com",
        help="This becomes your login. Your sign-in link goes here after payment.",
        label_visibility="collapsed",
    )
    st.caption("✓ Dashboard access straight after payment  ·  "
               "✓ Sign-in link by email  ·  ✓ Cancel any time")

    if st.button(
        "💳 Subscribe — pay by card",
        type="primary",
        use_container_width=True,
        disabled=(not email.strip() or "@" not in email),
    ):
        if "@" not in email or "." not in email.split("@")[-1]:
            st.error("That email looks invalid. Try again.")
        else:
            try:
                with st.spinner("Opening secure checkout..."):
                    checkout_url = create_checkout_session(email.strip(), tier)
                _safe = html.escape(checkout_url, quote=True)
                st.success("Taking you to Stripe...")
                st.markdown(
                    f'<meta http-equiv="refresh" content="0; url={_safe}">'
                    f'<p>If nothing happens, <a href="{_safe}" target="_self">'
                    "open Stripe Checkout</a>.</p>",
                    unsafe_allow_html=True,
                )
                st.stop()
            except Exception as e:
                st.error(f"Could not open checkout: {e}")
                st.info(f"If this keeps happening, email **{RATES_TEAM_EMAIL}** "
                        "and we'll set you up directly.")

st.write("")

# ── Lost sign-in link ────────────────────────────────────────────────────
with st.expander("Already subscribed? Get your sign-in link"):
    with st.form("sub_link", clear_on_submit=False, border=False):
        _link_email = st.text_input("Subscriber email", placeholder="you@example.com")
        if st.form_submit_button("Email me my sign-in link", use_container_width=True):
            _e = _link_email.strip().lower()
            if "@" not in _e:
                st.error("Enter the email you subscribed with.")
            else:
                from dashboard.state import _subscriber_emails, send_subscriber_sign_in_email
                if _e in _subscriber_emails():
                    send_subscriber_sign_in_email(_e)
                # Same answer either way, so the form doesn't reveal who subscribes.
                st.success(f"If {_e} has an active subscription, its sign-in "
                           "link is on its way. Check spam if it hasn't arrived "
                           "in a few minutes.")

st.divider()


# ── FAQ ──────────────────────────────────────────────────────────────────
with st.expander("FAQ — billing, sign-in, cancelling"):
    st.markdown(
        f"""
**Is the newsletter included?**
No. The dashboard and the newsletter are separate subscriptions. The
newsletter's free and paid plans are on
[Substack]({SUBSTACK_SIGNUP_URL}).

**How do I sign in?**
After payment you land on the dashboard already signed in, and your
sign-in link arrives by email. Bookmark it. Lost it? Use *Already
subscribed?* above.

**Can I cancel?**
Yes, any time: email **{RATES_TEAM_EMAIL}**. You keep access to the end of
the month you've paid for.

**What does the Founding lock mean?**
Your rate stays at $49 a month for 10 years, as long as the subscription
stays continuously active. Cancel and come back later and you rejoin at the
Pro rate.

**Which plan do I need?**
Founding and Pro are for personal use by one named person. If you use the
dashboard in your job, for an employer or for clients' money, the plan is
Professional, also for one named person. A desk or a team needs a corporate
licence.

**What are the {STAR} Desk pages?**
{_desk_pages}. They belong to the Professional plan.
{_desk_note}

**What's a corporate licence?**
Dashboard access for a desk or a firm at {CORPORATE_PRICE_LABEL} a month,
arranged and invoiced directly. Write to **{RATES_TEAM_EMAIL}**.

**Is this regulated financial advice?**
No. See the Methodology page and the Pro Terms. Macro Manv is a
research-grade analytics product, not investment advice.

**Refund policy?**
Cancel within 7 days of your first payment for a full refund. After that
it's month to month: cancel any time, with no refunds for part-months.
        """
    )

st.caption(
    "Macro Manv is run by Manveer Sahota. Payments by Stripe, charged in US "
    "dollars. Newsletter on Substack. Dashboard hosted on Streamlit Cloud."
)
