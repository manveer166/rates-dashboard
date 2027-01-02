"""Stripe checkout for the rates dashboard (Founding, Pro and Professional).

The dashboard is sold on its own. The Macro Manv newsletter is a separate
subscription on Substack, and corporate licences are arranged directly with
the rates team.

End-to-end flow:

  1. Reader picks a tier on /Subscribe and enters an email
       → create_checkout_session(email, tier) returns a Stripe-hosted URL
  2. Reader pays on Stripe Checkout
       → Stripe redirects to {DASHBOARD_URL}/?stripe_session=cs_xxx
  3. dashboard/state.py picks up the query param
       → process_completion(session_id) verifies the payment, signs the
         reader in and emails them a sign-in link
  4. From then on Stripe is the record of who has paid:
       active_dashboard_subscribers() lists every active Founding / Pro /
       Professional subscription. Access survives Streamlit Cloud redeploys (which wipe
       local files) and ends when the subscription does.

Only STRIPE_SECRET_KEY has to be set. The three prices are found by their
lookup keys and created on first use if the account doesn't have them yet.
STRIPE_FOUNDING_PRICE_ID / STRIPE_PRO_PRICE_ID / STRIPE_PROFESSIONAL_PRICE_ID
still override, if set.

All operations are idempotent — calling process_completion on the same
session_id twice doesn't double-credit.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

# Stripe SDK is loaded lazily so the module import never fails if the
# library or the API key is missing in the environment.

_ROOT = Path(__file__).parent.parent.parent
TIERS_PATH        = _ROOT / "data" / "subscriber_tiers.json"
COMP_QUEUE_PATH   = _ROOT / "data" / "substack_comp_queue.json"
SESSIONS_PATH     = _ROOT / "data" / "stripe_sessions.json"

DEFAULT_DASHBOARD_URL = "https://rates-dashboard-6gmz8swptjxoapenjwptgm.streamlit.app"
SUBSTACK_SIGNUP_URL   = "https://manveersahota.substack.com/subscribe"
RATES_TEAM_EMAIL      = "ratesteam@macromanv.com"
CORPORATE_PRICE_LABEL = "£1,000"


# ── Configuration ────────────────────────────────────────────────────────
def _secret(key: str, default: str = "") -> str:
    """Read a secret from Streamlit secrets, then env, then default."""
    try:
        import streamlit as st
        if hasattr(st, "secrets") and key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.getenv(key, default)


def _stripe():
    """Lazy-init Stripe SDK with the secret key. Returns the module."""
    import stripe
    stripe.api_key = _secret("STRIPE_SECRET_KEY", "")
    if not stripe.api_key:
        raise RuntimeError(
            "STRIPE_SECRET_KEY is not configured. Set it in "
            ".streamlit/secrets.toml or as an env var."
        )
    return stripe


def dashboard_url() -> str:
    return (_secret("DASHBOARD_URL", DEFAULT_DASHBOARD_URL) or DEFAULT_DASHBOARD_URL).rstrip("/")


# Tier → Stripe price. Founding and Pro unlock the same pages; Founding is
# the launch rate: first 100 subscribers, locked for 10 years while the
# subscription stays active. Professional is the plan for use at work: one
# named user, everything in Pro plus the pages starred in
# dashboard/components/professional.py.
TIER_CONFIG = {
    "founding": {
        "display_name": "Founding",
        "price_usd":    49,
        "interval":     "month",
        "lock_years":   10,
        "limit":        100,
        "price_id_key": "STRIPE_FOUNDING_PRICE_ID",
        "lookup_key":   "mm_dashboard_founding_monthly_usd",
        "product_name": "Macro Manv Rates Dashboard — Founding",
        "product_description": (
            "Full Pro access to the Macro Manv rates dashboard. $49 a month, "
            "locked for 10 years while the subscription stays active. "
            "First 100 subscribers."),
    },
    "pro": {
        "display_name": "Pro",
        "price_usd":    99,
        "interval":     "month",
        "lock_years":   None,
        "limit":        None,
        "price_id_key": "STRIPE_PRO_PRICE_ID",
        "lookup_key":   "mm_dashboard_pro_monthly_usd",
        "product_name": "Macro Manv Rates Dashboard — Pro",
        "product_description": (
            "Full Pro access to the Macro Manv rates dashboard. $99 a month, "
            "cancel any time."),
    },
    "professional": {
        "display_name": "Professional",
        "price_usd":    249,
        "interval":     "month",
        "lock_years":   None,
        "limit":        None,
        "price_id_key": "STRIPE_PROFESSIONAL_PRICE_ID",
        "lookup_key":   "mm_dashboard_professional_monthly_usd",
        "product_name": "Macro Manv Rates Dashboard — Professional",
        "product_description": (
            "The Macro Manv rates dashboard for use in your job: one named "
            "user, everything in Pro plus the Desk pages. $249 a month, "
            "cancel any time."),
    },
}

# Which plan counts when one email holds more than one subscription.
_PLAN_RANK = {"pro": 1, "founding": 2, "professional": 3}

STATEMENT_DESCRIPTOR = "MACRO MANV DASHBOARD"   # ≤ 22 chars, shown on card statements
_ACTIVE_STATUSES = ("active", "trialing", "past_due")
_CACHE_TTL = 600   # seconds
_cache: dict = {}


def _cached(key: str, fn, ttl: int = _CACHE_TTL):
    hit = _cache.get(key)
    now = time.time()
    if hit and now - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (now, val)
    return val


def clear_stripe_cache() -> None:
    """Forget cached prices and subscriber lists (after a new payment)."""
    for k in [k for k in _cache if not k.startswith("price:")]:
        _cache.pop(k, None)


def stripe_configured() -> bool:
    """True iff STRIPE_SECRET_KEY is set. Prices are created on first use."""
    return bool(_secret("STRIPE_SECRET_KEY"))


def _ensure_price(tier: str) -> str:
    """Find the tier's price by lookup key; create product + price if the
    account doesn't have it yet. Returns the price ID."""
    cfg = TIER_CONFIG[tier]
    stripe = _stripe()
    found = stripe.Price.list(lookup_keys=[cfg["lookup_key"]], active=True, limit=1)
    if found.data:
        return found.data[0].id
    meta = {"app": "rates-dashboard", "tier": tier}
    product = stripe.Product.create(
        name=cfg["product_name"],
        description=cfg["product_description"],
        statement_descriptor=STATEMENT_DESCRIPTOR,
        metadata=meta,
    )
    try:
        price = stripe.Price.create(
            product=product.id,
            currency="usd",
            unit_amount=cfg["price_usd"] * 100,
            recurring={"interval": cfg["interval"]},
            lookup_key=cfg["lookup_key"],
            metadata=meta,
        )
    except Exception:
        # Another session created it at the same moment: use theirs.
        found = stripe.Price.list(lookup_keys=[cfg["lookup_key"]], active=True, limit=1)
        if not found.data:
            raise
        stripe.Product.modify(product.id, active=False)
        return found.data[0].id
    stripe.Product.modify(product.id, default_price=price.id)
    return price.id


def stripe_price_id_for(tier: str) -> Optional[str]:
    cfg = TIER_CONFIG.get(tier)
    if not cfg:
        return None
    override = _secret(cfg["price_id_key"], "")
    if override:
        return override
    if not stripe_configured():
        return None
    return _cached(f"price:{tier}", lambda: _ensure_price(tier), ttl=24 * 3600)


# ── Who has paid (Stripe is the record) ──────────────────────────────────
def _tier_by_price_id() -> dict:
    out = {}
    for tier in TIER_CONFIG:
        pid = stripe_price_id_for(tier)
        if pid:
            out[pid] = tier
    return out


def _fetch_plans_held() -> dict:
    """{email: every dashboard plan that email has an active subscription to}."""
    stripe = _stripe()
    by_price = _tier_by_price_id()
    held: dict = {}
    for pid, tier in by_price.items():
        for status in _ACTIVE_STATUSES:
            page = stripe.Subscription.list(price=pid, status=status, limit=100,
                                            expand=["data.customer"])
            for sub in page.auto_paging_iter():
                cust = sub.customer
                email = (getattr(cust, "email", None) or "").strip().lower()
                if not email:
                    continue
                held.setdefault(email, set()).add(tier)
    return held


def _plans_held() -> dict:
    return _cached("subscribers", _fetch_plans_held)


def _fetch_active_subscribers() -> dict:
    # Professional outranks Founding, which outranks Pro, if someone holds
    # more than one.
    return {email: max(plans, key=lambda t: _PLAN_RANK.get(t, 0))
            for email, plans in _plans_held().items()}


def active_dashboard_subscribers() -> dict:
    """{email: 'founding' | 'pro' | 'professional'} for every active dashboard subscription.
    Cached for ten minutes. Empty if Stripe isn't configured or unreachable."""
    if not stripe_configured():
        return {}
    try:
        return _fetch_active_subscribers()
    except Exception:
        return {}


def stripe_tier_for_email(email: str) -> Optional[str]:
    email = (email or "").strip().lower()
    if not email:
        return None
    return active_dashboard_subscribers().get(email)


def founding_seats_taken() -> int:
    """Active Founding subscriptions, whatever else their holders also pay for."""
    if not stripe_configured():
        return 0
    try:
        return sum(1 for plans in _plans_held().values() if "founding" in plans)
    except Exception:
        return 0


def founding_available() -> bool:
    limit = TIER_CONFIG["founding"]["limit"]
    return founding_seats_taken() < limit


# ── Checkout session creation ────────────────────────────────────────────
def create_checkout_session(email: str, tier: str,
                              success_url_base: str = None) -> str:
    """Create a Stripe Checkout Session for an email + tier and return the
    hosted checkout URL. Stripe sends the reader back to
    {success_url_base}/?stripe_session=cs_xxx after payment."""
    if tier not in TIER_CONFIG:
        raise ValueError(f"Unknown tier '{tier}'.")
    if tier == "founding" and not founding_available():
        raise ValueError("The 100 Founding seats have gone. Pro is still open.")
    price_id = stripe_price_id_for(tier)
    if not price_id:
        raise ValueError(
            f"No Stripe price for tier='{tier}'. Is STRIPE_SECRET_KEY set?")

    stripe = _stripe()
    base = (success_url_base or dashboard_url()).rstrip("/")
    email_l = email.strip().lower()
    meta = {"tier": tier, "email": email_l, "app": "rates-dashboard"}

    session = stripe.checkout.Session.create(
        mode="subscription",
        line_items=[{"price": price_id, "quantity": 1}],
        customer_email=email_l,
        client_reference_id=email_l,
        metadata=meta,
        subscription_data={"metadata": meta},
        success_url=f"{base}/?stripe_session={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{base}/Subscribe",
        allow_promotion_codes=True,
        # Professional is bought for work, so its invoices carry an address.
        billing_address_collection="required" if tier == "professional" else "auto",
    )
    _record_session(session.id, email_l, tier, "created")
    return session.url


# ── Session-completion handling ──────────────────────────────────────────
def _as_dict(obj) -> dict:
    """StripeObject → plain dict (stripe-python 13+ objects have no .get)."""
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    to_dict = getattr(obj, "to_dict", None)
    return to_dict() if callable(to_dict) else {}


def process_completion(session_id: str) -> dict:
    """Verify a checkout session with Stripe and record the reader's tier.

    Returns a result dict with keys: ok (bool), email, tier, message.
    Idempotent: calling twice on the same session_id is safe.
    """
    try:
        stripe = _stripe()
        s = stripe.checkout.Session.retrieve(session_id)
    except Exception as e:
        return {"ok": False, "email": None, "tier": None,
                "message": f"Could not verify session: {e}"}

    meta = _as_dict(getattr(s, "metadata", None))
    details = getattr(s, "customer_details", None)
    email = (meta.get("email") or getattr(s, "customer_email", None)
             or getattr(details, "email", None) or "").strip().lower()
    tier = meta.get("tier") or "pro"

    if s.payment_status != "paid" or s.status != "complete":
        return {"ok": False, "email": email or None, "tier": tier,
                "message": f"Payment status is '{s.payment_status}', not yet paid."}
    if not email:
        return {"ok": False, "email": None, "tier": tier,
                "message": "Stripe session has no email, so access can't be set up."}

    first_time = _load_sessions().get(session_id, {}).get("status") != "processed"
    # No local tier write: access comes from active_dashboard_subscribers(),
    # so it ends when the subscription does. Manual grants still use the file.
    _record_session(session_id, email, tier, "processed")
    clear_stripe_cache()

    return {"ok": True, "email": email, "tier": tier, "first_time": first_time,
            "message": f"{TIER_CONFIG.get(tier, {}).get('display_name', tier)} access is on for {email}."}


# ── Subscriber tier store (data/subscriber_tiers.json) ──────────────────
def _load_tiers() -> dict:
    if TIERS_PATH.exists():
        try:
            return json.loads(TIERS_PATH.read_text())
        except Exception:
            return {}
    return {}


def _save_tiers(d: dict) -> None:
    TIERS_PATH.parent.mkdir(parents=True, exist_ok=True)
    TIERS_PATH.write_text(json.dumps(d, indent=2))


def set_subscriber_tier(email: str, tier: str) -> None:
    """Idempotent — sets the tier whether or not the user existed."""
    email = email.strip().lower()
    d = _load_tiers()
    # Preserve any _format_note / _examples keys
    d[email] = tier
    _save_tiers(d)


def get_subscriber_tier(email: str) -> Optional[str]:
    email = (email or "").strip().lower()
    if not email:
        return None
    return _load_tiers().get(email)


# ── Substack complimentary-subscription queue ───────────────────────────
def _load_comp_queue() -> list[dict]:
    if COMP_QUEUE_PATH.exists():
        try:
            return json.loads(COMP_QUEUE_PATH.read_text())
        except Exception:
            return []
    return []


def _save_comp_queue(q: list[dict]) -> None:
    COMP_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    COMP_QUEUE_PATH.write_text(json.dumps(q, indent=2, default=str))


def queue_substack_comp(email: str, tier: str,
                          source_session: str = "") -> None:
    """Append an email to the Substack comp queue. Idempotent — same email
    isn't queued twice if it's still pending."""
    email = email.strip().lower()
    q = _load_comp_queue()
    if any(e.get("email") == email and e.get("status") == "pending"
           for e in q):
        return
    q.append({
        "email":           email,
        "tier":            tier,
        "queued_at":       datetime.utcnow().isoformat() + "Z",
        "status":          "pending",
        "source_session":  source_session,
        "comped_at":       None,
    })
    _save_comp_queue(q)


def pending_substack_comps() -> list[dict]:
    return [e for e in _load_comp_queue() if e.get("status") == "pending"]


def mark_comps_processed(emails: list[str]) -> int:
    """Mark a list of emails as comped on Substack. Returns count updated."""
    emails_set = {e.strip().lower() for e in emails}
    q = _load_comp_queue()
    n = 0
    for e in q:
        if (e.get("email") in emails_set
                and e.get("status") == "pending"):
            e["status"]    = "comped"
            e["comped_at"] = datetime.utcnow().isoformat() + "Z"
            n += 1
    _save_comp_queue(q)
    return n


def comp_queue_csv() -> str:
    """Return a Substack-ready CSV: just emails, one per line.

    Substack's bulk-comp UI accepts a plain list of emails — no header
    required, no extra columns.
    """
    pending = pending_substack_comps()
    return "\n".join(e["email"] for e in pending) + ("\n" if pending else "")


# ── Stripe session log (idempotency + audit) ────────────────────────────
def _load_sessions() -> dict:
    if SESSIONS_PATH.exists():
        try:
            return json.loads(SESSIONS_PATH.read_text())
        except Exception:
            return {}
    return {}


def _save_sessions(d: dict) -> None:
    SESSIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SESSIONS_PATH.write_text(json.dumps(d, indent=2, default=str))


def _record_session(session_id: str, email: str, tier: str,
                     status: str) -> None:
    d = _load_sessions()
    d[session_id] = {
        "email":       (email or "").strip().lower(),
        "tier":        tier,
        "status":      status,
        "updated_at":  datetime.utcnow().isoformat() + "Z",
    }
    _save_sessions(d)


def list_subscribers_with_status() -> list[dict]:
    """All Stripe sessions we've seen, joined with current tier status.
    Useful for the Subscription Admin page."""
    sessions = _load_sessions()
    tiers    = _load_tiers()
    out = []
    for sid, s in sessions.items():
        email = s.get("email", "")
        out.append({
            "session_id":    sid,
            "email":         email,
            "tier_at_pay":   s.get("tier"),
            "current_tier":  tiers.get(email, "free"),
            "status":        s.get("status"),
            "updated_at":    s.get("updated_at"),
        })
    return sorted(out, key=lambda r: r.get("updated_at") or "", reverse=True)
