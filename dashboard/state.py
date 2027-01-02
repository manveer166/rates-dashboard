"""Streamlit session state and cached data loading — optimised for fast startup."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import hashlib
import hmac
import inspect
import logging
import os
import smtplib
import threading
import time
from datetime import datetime
from email.mime.text import MIMEText

import json

import pandas as pd
import streamlit as st

from config import DEFAULT_END_DATE, DEFAULT_START_DATE

logger = logging.getLogger(__name__)

CACHE_DIR          = Path(__file__).parent.parent / "data" / "cache"
EMAIL_ACCESS_FILE  = Path(__file__).parent.parent / "data" / "page_email_access.json"

# The market data the Mac publishes with the agents' feed (agents/feed.py on the Mac, `agents-feed` branch):
# the live dashboard starts from the Mac's own cache instead of refetching every source after each restart,
# so both copies show the same numbers. The Mac's own copy never downloads it: it is the source.
MARKET_FEED_URL = os.environ.get(
    "AGENTS_FEED_URL", "https://raw.githubusercontent.com/manveer166/rates-dashboard/agents-feed").rstrip("/")
MARKET_FEED_FILE, MARKET_FEED_STAMP = "market/master.parquet", "market/stamp.json"
MARKET_FEED_CHECK_H = 1.0  # a copy older than this asks the feed whether the Mac has written a newer one
MARKET_FEED_MAX_AGE_H = 96.0  # the Mac's copy is served as it is up to this age (covers a weekend); older, this copy fetches


# ── Per-page email access helpers ─────────────────────────────────────────────

def load_page_email_access() -> dict:
    """Return the page→email-list config.  Safe even if file missing."""
    if EMAIL_ACCESS_FILE.exists():
        try:
            return json.loads(EMAIL_ACCESS_FILE.read_text())
        except Exception:
            pass
    return {}


def save_page_email_access(data: dict) -> None:
    EMAIL_ACCESS_FILE.parent.mkdir(parents=True, exist_ok=True)
    EMAIL_ACCESS_FILE.write_text(json.dumps(data, indent=2))


def check_email_for_page(email: str, slug: str) -> bool:
    """Return True if *email* (lowercased) is approved for *slug*."""
    cfg = load_page_email_access()
    page = cfg.get(slug, {})
    if not page.get("enabled", False):
        return False
    approved = [e.strip().lower() for e in page.get("emails", [])]
    return email.strip().lower() in approved


# ---------------------------------------------------------------------------
# Fast path: read parquet from disk — no network, <100ms
# ---------------------------------------------------------------------------

def _feed_headers() -> dict | None:
    """The read-only token for the feed, from the secrets or the environment (needed once the repo is private)."""
    tok = ""
    try:
        tok = str(st.secrets.get("AGENTS_FEED_TOKEN", "") or "")
    except Exception:
        pass
    tok = (tok or os.environ.get("AGENTS_FEED_TOKEN", "")).strip()
    return {"Authorization": f"Bearer {tok}"} if tok else None


def _feed_mark() -> Path:
    """Holds the write time of the Mac's copy last taken from the feed."""
    return CACHE_DIR / "master.feed"


def served_from_feed() -> bool:
    """True while the copy on disk is the Mac's published one and younger than MARKET_FEED_MAX_AGE_H.

    Then the page shows it as it is, with its age on the banner, rather than refetching every source:
    the Mac is the source, and a cold refetch here is what left the page loading for minutes."""
    master = CACHE_DIR / "master.parquet"
    try:
        same = abs(float(_feed_mark().read_text()) - master.stat().st_mtime) < 1
    except Exception:
        return False
    return same and cache_age_hours() < MARKET_FEED_MAX_AGE_H


def sync_market_from_feed(force: bool = False) -> bool:
    """Bring in the Mac's published market data when this copy has none, or an older one. True if it did.

    Quiet and quick: one small stamp request at most once an hour, and the data file only when it is newer.
    The file keeps the Mac's write time, so the freshness banner shows the data's real age."""
    if os.environ.get("MACROMANV_DESK") == "1":
        return False
    master = CACHE_DIR / "master.parquet"
    have = master.stat().st_mtime if master.exists() else 0.0
    if not force and have and time.time() - have < MARKET_FEED_CHECK_H * 3600:
        return False
    try:
        import requests
        r = requests.get(f"{MARKET_FEED_URL}/{MARKET_FEED_STAMP}", timeout=10, headers=_feed_headers())
        if not r.ok:
            return False
        written = float(json.loads(r.text).get("written", 0))
        if written <= have:
            return False
        r = requests.get(f"{MARKET_FEED_URL}/{MARKET_FEED_FILE}", timeout=60, headers=_feed_headers())
        if not r.ok or not r.content:
            return False
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = master.with_suffix(".feed.part")
        tmp.write_bytes(r.content)
        if pd.read_parquet(tmp).empty:  # never swap a good copy for an empty or broken one
            tmp.unlink(missing_ok=True)
            return False
        tmp.replace(master)
        os.utime(master, (written, written))
        _feed_mark().write_text(str(written))
        return True
    except Exception as e:  # the feed is a convenience: the dashboard still fetches for itself without it
        logger.info("market feed not used: %s", e)
        return False


@st.cache_data(ttl=3600, show_spinner=False)
def _load_from_disk() -> pd.DataFrame:
    """Read the newest on-disk parquets. Returns empty DF if none exist."""
    sync_market_from_feed()
    if not CACHE_DIR.exists():
        return pd.DataFrame()

    master = CACHE_DIR / "master.parquet"
    if master.exists():
        try:
            return pd.read_parquet(master)
        except Exception:
            pass

    # Merge latest treasury + fred parquets
    tsy_files  = sorted(CACHE_DIR.glob("treasury_*.parquet"), key=lambda p: p.stat().st_mtime)
    fred_files = sorted(CACHE_DIR.glob("fred_*.parquet"),     key=lambda p: p.stat().st_mtime)
    tsy  = pd.read_parquet(tsy_files[-1])  if tsy_files  else pd.DataFrame()
    fred = pd.read_parquet(fred_files[-1]) if fred_files else pd.DataFrame()

    if tsy.empty and fred.empty:
        return pd.DataFrame()

    if tsy.empty:
        df = fred
    elif fred.empty:
        df = tsy
    else:
        tsy.index  = pd.to_datetime(tsy.index)
        fred.index = pd.to_datetime(fred.index)
        df = tsy.join(fred, how="outer")

    df = df.sort_index().ffill(limit=3)
    core = [c for c in ["2Y", "5Y", "10Y", "30Y"] if c in df.columns]
    if core:
        df = df.dropna(subset=core, how="all")

    try:
        df.to_parquet(master)
    except Exception:
        pass
    return df


# ---------------------------------------------------------------------------
# Slow path: full network fetch — only on Refresh or first-ever run
# ---------------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner="Fetching latest market data…")
def _load_from_network(start: str, end: str) -> pd.DataFrame:
    from data.pipeline import DataPipeline
    df = DataPipeline(start_date=start, end_date=end, use_cache=False).load()
    if not df.empty:
        try:
            df.to_parquet(CACHE_DIR / "master.parquet")
        except Exception:
            pass
    return df


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _secret(key: str, default: str) -> str:
    """Read from st.secrets if available, fall back to *default*.

    st.secrets raises FileNotFoundError when no secrets.toml exists at all
    (even with .get()), so a plain try/except is the safest approach for
    local dev where the file may not be on the Streamlit search path."""
    try:
        return st.secrets[key]
    except (FileNotFoundError, KeyError):
        return default


def _send_login_email(username: str, password_used: str, role: str, ip: str) -> None:
    """Fire-and-forget login notification. Silently skipped if creds missing.

    Recipient defaults to GMAIL_USER but can be overridden by setting
    BETA_NOTIFY_TO in secrets (e.g. send to a private inbox separate
    from the admin Gmail used for SMTP auth).
    """
    gmail_user = _secret("GMAIL_USER", "")
    gmail_pass = _secret("GMAIL_APP_PASSWORD", "")
    if not gmail_user or not gmail_pass:
        return

    notify_to  = _secret("BETA_NOTIFY_TO", gmail_user) or gmail_user

    now = datetime.now().strftime("%d %b %Y %H:%M:%S")
    body = f"{username} | {password_used} | {role} | {ip} | {now}"

    def _send():
        try:
            msg = MIMEText(body)
            msg["Subject"] = f"login: {username}"
            msg["From"]    = gmail_user
            msg["To"]      = notify_to
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as s:
                s.login(gmail_user, gmail_pass)
                s.send_message(msg)
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()


def _build_session_summary(user_email: str, since_iso: str) -> str:
    """Return a multi-line summary of what `user_email` did since `since_iso`.
    Empty string if no activity. Tolerant of missing/empty data — never raises.
    """
    try:
        from dashboard.components.beta_users import load_activity_df
        df = load_activity_df()
        if df.empty or not since_iso:
            return ""
        df = df.copy()
        df["ts"] = pd.to_datetime(df["ts"], utc=True, errors="coerce")
        since_ts = pd.to_datetime(since_iso, utc=True, errors="coerce")
        user_df = df[(df["user_email"] == user_email.lower())
                     & (df["ts"] > since_ts)]
        if user_df.empty:
            return ""
        n_views    = len(user_df)
        n_distinct = int(user_df["page"].nunique())
        first_seen = user_df["ts"].min()
        last_seen  = user_df["ts"].max()
        duration_min = round((last_seen - first_seen).total_seconds() / 60.0, 1)
        top_pages = (user_df.groupby("page").size()
                     .sort_values(ascending=False).head(5))
        lines = [
            f"  Page views:     {n_views}",
            f"  Distinct pages: {n_distinct}",
            f"  First action:   {first_seen.strftime('%Y-%m-%d %H:%M:%S UTC')}",
            f"  Last action:    {last_seen.strftime('%Y-%m-%d %H:%M:%S UTC')}",
            f"  Duration:       {duration_min} min",
            "",
            "  Top pages:",
        ]
        for page, count in top_pages.items():
            lines.append(f"    {count:>3} × {page}")
        # Full timeline (last 30 events)
        recent = user_df.sort_values("ts", ascending=False).head(30)
        lines.append("")
        lines.append("  Recent timeline (last 30):")
        for _, row in recent.iterrows():
            ts = row["ts"].strftime("%H:%M:%S")
            page = row["page"]
            action = row.get("action", "view")
            lines.append(f"    {ts}  {action:<6}  {page}")
        return "\n".join(lines)
    except Exception:
        return ""


def _send_beta_login_email(user: dict, role: str, ip: str) -> None:
    """Beta-user login notification with session summary.

    Sent on every successful beta-tester auth. Body includes:
      • login event details (slot email, real name, org, IP, time)
      • a summary of what this user did since their previous login
        (page views, top pages, recent timeline) — only if there was
        activity. First-ever logins skip the summary.

    Silently skipped if SMTP creds missing. Fire-and-forget like the
    base _send_login_email — page render is never blocked.
    """
    gmail_user = _secret("GMAIL_USER", "")
    gmail_pass = _secret("GMAIL_APP_PASSWORD", "")
    if not gmail_user or not gmail_pass:
        return

    notify_to  = _secret("BETA_NOTIFY_TO", gmail_user) or gmail_user

    email      = (user.get("email") or "").lower()
    # Who holds the seat is kept off the public site (data/beta_signups.json is
    # in a public repo). It is read from the private list where that exists.
    try:
        from dashboard.components.beta_credentials import holder_of as _holder_of
        _held = _holder_of(email)
    except Exception:
        _held = {}
    real_name  = user.get("name") or _held.get("name") or "(not set)"
    real_email = _held.get("email") or "(kept off the public site: see Dashboard logins in the desk app)"
    org        = user.get("organisation") or _held.get("organisation") or "(not set)"
    # last_login_at on `user` is the PREVIOUS login (authenticate()
    # mutated the JSON store after reading the record, so the in-memory
    # record returned still holds the old value).
    prev_login = user.get("last_login_at") or ""
    is_first_login = not prev_login

    now_str    = datetime.now().strftime("%d %b %Y %H:%M:%S")

    summary    = _build_session_summary(email, prev_login)

    # Subject line shouts about first logins so they stand out in the inbox
    if is_first_login:
        subject = f"🎉 FIRST LOGIN: {email}" + (
            f" ({real_name})" if real_name and real_name != "(not set)" else ""
        )
    else:
        subject = f"beta login + summary: {email}"

    header_line = (
        "🎉 FIRST LOGIN — this tester has just used their access for the "
        "first time. Welcome them via Gmail if you haven't already."
        if is_first_login else
        "Beta tester logged in"
    )

    body_lines = [
        header_line,
        "",
        f"  Slot login:   {email}",
        f"  Real email:   {real_email}",
        f"  Real name:    {real_name}",
        f"  Organisation: {org}",
        f"  Role:         {role}",
        f"  IP:           {ip}",
        f"  Time (local): {now_str}",
        f"  Prev login:   {prev_login or '(first login ever)'}",
        "",
        "─" * 50,
    ]
    if summary:
        body_lines += ["Activity since previous login:", "", summary]
    elif is_first_login:
        body_lines += [
            "First login ever — no previous activity to summarise yet.",
            "Future logins will include a session summary in this email.",
        ]
    else:
        body_lines += ["No activity recorded since previous login."]

    def _send():
        try:
            msg = MIMEText(body)
            msg["Subject"] = subject
            msg["From"]    = gmail_user
            msg["To"]      = notify_to
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as s:
                s.login(gmail_user, gmail_pass)
                s.send_message(msg)
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()


def _clear_user_session_state() -> None:
    """Wipe every session_state key except the auth markers we're about
    to set, then stamp a fresh `session_started_at` for the logout
    email's session-length calculation.

    Streamlit's session_state lives in the BROWSER tab, not in the user
    identity. Without this, a logout-then-login-as-someone-else in the
    same tab leaves stale data lying around.
    """
    keep = {
        # Auth markers being set right after this call:
        "site_authenticated", "site_admin", "site_user",
        "site_user_email", "site_user_id", "page_lock", "site_role",
        "site_sub_email",
    }
    for k in list(st.session_state.keys()):
        if k not in keep:
            try:
                del st.session_state[k]
            except Exception:
                pass
    # Mark when this new session began — read on logout
    st.session_state["session_started_at"] = (
        datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    )


def _log_login(who: str, role: str, ip: str) -> None:
    """One 'login' event in the activity log for every sign-in, so the admin Users page sees every
    reader (and every admin sign-in). Never blocks or breaks the login."""
    st.session_state["site_role"] = role
    try:
        from dashboard.components.beta_users import log_activity
        log_activity(who, "Login", action="login", extra={"role": role, "ip": ip})
    except Exception:
        pass


def _redirect_to_home() -> None:
    """Send the user to the Home page after login. Falls back to a plain
    rerun if Streamlit's switch_page isn't available / errors."""
    try:
        st.switch_page("views/00_Home.py")
    except Exception:
        st.rerun()


def _now_iso_utc() -> str:
    return datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def _send_logout_email(
    user_display:        str,
    user_email:          str,
    user_role:           str,
    session_started_at:  str,
    is_admin_session:    bool = False,
) -> None:
    """Fire-and-forget logout notification with a session summary.
    Symmetric to _send_beta_login_email — same header block + an
    activity recap that runs from login → logout.

    user_email is the slot login (e.g. beta06@macromanv.com) for beta
    testers; empty for admin/viewer logouts.
    """
    gmail_user = _secret("GMAIL_USER", "")
    gmail_pass = _secret("GMAIL_APP_PASSWORD", "")
    if not gmail_user or not gmail_pass:
        return
    notify_to = _secret("BETA_NOTIFY_TO", gmail_user) or gmail_user

    now_local = datetime.now().strftime("%d %b %Y %H:%M:%S")

    # Session length (login → now)
    duration_str = "(unknown)"
    if session_started_at:
        try:
            start = pd.to_datetime(session_started_at, utc=True)
            secs  = (pd.Timestamp.utcnow() - start).total_seconds()
            if secs < 60:
                duration_str = f"{int(secs)} sec"
            elif secs < 3600:
                duration_str = f"{secs/60:.1f} min"
            else:
                duration_str = f"{secs/3600:.2f} h"
        except Exception:
            pass

    # Pull real-name / real-email / org from the committed JSON, if any
    real_email = "(not assigned)"
    real_name  = user_display or "(unknown)"
    org        = "(not set)"
    if user_email:
        try:
            from dashboard.components.beta_users import get_signup_by_email
            r = get_signup_by_email(user_email)
            if r:
                real_name  = r.get("name")         or real_name
                org        = r.get("organisation") or org
            # who holds the seat: the private list on this machine, never the public file
            from dashboard.components.beta_credentials import holder_of as _holder_of
            _held = _holder_of(user_email)
            real_email = _held.get("email")        or "(kept off the public site: see Dashboard logins in the desk app)"
            real_name  = _held.get("name")         or real_name
            org        = _held.get("organisation") or org
        except Exception:
            pass

    # Session summary — pages they hit between login and now
    summary = ""
    if user_email and session_started_at:
        summary = _build_session_summary(user_email, session_started_at)

    # Subject
    who = user_email or user_display or "(unknown)"
    if is_admin_session:
        subject = f"admin logout: {who} ({duration_str} session)"
    else:
        subject = f"beta logout: {who} ({duration_str} session)"

    body_lines = [
        "Session ended — user logged out",
        "",
        f"  Slot login:     {user_email or '(admin)'}",
        f"  Real email:     {real_email}",
        f"  Real name:      {real_name}",
        f"  Organisation:   {org}",
        f"  Role:           {user_role}",
        f"  Time (local):   {now_local}",
        f"  Session start:  {session_started_at or '(unknown)'}",
        f"  Session length: {duration_str}",
        "",
        "─" * 50,
    ]
    if summary:
        body_lines += ["Session activity:", "", summary]
    elif user_email:
        body_lines += [
            "No page views recorded during this session.",
            "(Tester logged in and out without navigating.)",
        ]
    else:
        body_lines += [
            "(Admin session — page-view tracking is disabled for admins.)"
        ]

    body = "\n".join(body_lines)

    def _send():
        try:
            msg = MIMEText(body)
            msg["Subject"] = subject
            msg["From"]    = gmail_user
            msg["To"]      = notify_to
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as s:
                s.login(gmail_user, gmail_pass)
                s.send_message(msg)
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()


def _get_client_ip() -> str:
    """Best-effort client IP — uses st.context.headers (Streamlit ≥1.37)."""
    try:
        headers = st.context.headers
        if headers:
            return headers.get("X-Forwarded-For", headers.get("X-Real-Ip", "unknown"))
    except Exception:
        pass
    return "unknown"


# No default: this repo is public, so a fallback here would be a password anyone can read. With no
# ADMIN_PASSWORD in the secrets, admin sign-in by password is off (the Mac app's own copy still opens as admin).
ADMIN_PASSWORD  = str(_secret("ADMIN_PASSWORD", "")).strip()

# Optional recovery code — accepted in place of ADMIN_PASSWORD when the
# primary password is forgotten. Generate with:
#     openssl rand -hex 16        # 32-char hex (recommended)
# Store in secrets.toml as ADMIN_BACKUP_CODE = "…" or set the env var
# on Fly with:    fly secrets set ADMIN_BACKUP_CODE=…
# Leave empty to disable backup-code login entirely (default).
ADMIN_BACKUP_CODE = _secret("ADMIN_BACKUP_CODE", "").strip()

# Named viewer passwords — each password maps to a user label so login
# notifications can tell you WHO logged in. Set them in the secrets as a
# comma-separated "password:name" list, for example
#     VIEWER_PASSWORDS = "a-long-random-password:Ann,another-long-one:Bob"
# No default and no real example here: this repo is public, so a password
# written in this file is one anyone can read. With none set, no viewer
# password works.
_VIEWER_RAW = str(_secret("VIEWER_PASSWORDS", "") or "")
VIEWER_PASSWORDS = {}  # {password: display_name}
for entry in _VIEWER_RAW.split(","):
    entry = entry.strip()
    if not entry:
        continue  # an empty entry must never become an empty password
    if ":" in entry:
        pw, name = entry.split(":", 1)
        if pw.strip():
            VIEWER_PASSWORDS[pw.strip()] = name.strip()
    else:
        VIEWER_PASSWORDS[entry] = entry  # use password as name fallback

# Backwards-compat aliases ("" when no viewer password is set; never a built-in one)
VIEWER_PASSWORD = list(VIEWER_PASSWORDS.keys())[0] if VIEWER_PASSWORDS else ""
SITE_PASSWORD = VIEWER_PASSWORD

# Page-specific passwords — each maps to exactly one page slug (the filename stem).
# Format in secrets.toml:  PAGE_PASSWORDS = "vol:07_Vol_Surface,scanner:02_RV_Scanner"
_PAGE_PWS_RAW = _secret("PAGE_PASSWORDS", "")
PAGE_PASSWORDS_MAP: dict = {}   # {password: page_slug}
for _pentry in _PAGE_PWS_RAW.split(","):
    _pentry = _pentry.strip()
    if ":" in _pentry:
        _ppw, _pslug = _pentry.split(":", 1)
        if _ppw.strip() and _pslug.strip():
            PAGE_PASSWORDS_MAP[_ppw.strip()] = _pslug.strip()

# ── Persistent auth via query params ─────────────────────────────────────
# Streamlit session state is keyed by the websocket connection. If the user
# clicks an HTML <a href="..."> link (as the header does), the browser may do
# a full page reload, the websocket dies, and a new (logged-out) session is
# created. To survive that, we mirror the auth state into ?auth=<token>
# query param. The token is an HMAC of the role using a server-side secret,
# so it cannot be forged without knowing the secret.
#
# No usable default: this repo is public, so a secret written here would let
# anyone forge a sign-in link, admin included. With no AUTH_SECRET in the
# secrets a random one is made each time the app starts: a signed-in session
# survives a page reload but not a restart, and emailed sign-in links stop
# working at the next restart. Set AUTH_SECRET to keep them.
_AUTH_SECRET = str(_secret("AUTH_SECRET", "") or "").strip()
if not _AUTH_SECRET or _AUTH_SECRET == "change-me-in-production":
    import os as _os
    _AUTH_SECRET = _os.urandom(32).hex()


def _auth_token(role: str) -> str:
    """Deterministic, unforgeable token for a role ('admin' or 'viewer')."""
    return hmac.new(_AUTH_SECRET.encode(), role.encode(), hashlib.sha256).hexdigest()[:16]


def auth_query_string() -> str:
    """Return '?auth=<token>' for the current authed user, or '' if not authed.
    Used by the header links so auth survives a full page reload."""
    if st.session_state.get("site_admin"):
        return f"?auth={_auth_token('admin')}"
    _lock = st.session_state.get("page_lock", "")
    if _lock:
        return f"?auth={_auth_token(f'page:{_lock}')}"
    _beta_email = st.session_state.get("site_user_email", "")
    if _beta_email:
        return f"?auth={_auth_token(f'beta:{_beta_email}')}"
    _sub_email = st.session_state.get("site_sub_email", "")
    if _sub_email:
        return f"?auth={_auth_token(f'sub:{_sub_email}')}"
    if st.session_state.get("site_authenticated"):
        return f"?auth={_auth_token('viewer')}"
    return ""


def is_admin() -> bool:
    """True if the current session is logged in with the admin password."""
    return bool(st.session_state.get("site_admin"))


def require_admin(message: str = "Admin only — log in with the admin password to make changes.") -> bool:
    """Render an info banner and return False if the current user is not admin.
    Use to gate write actions inside pages."""
    if is_admin():
        return True
    st.info(f"🔒 {message}")
    return False


def _restore_auth_from_query_params() -> bool:
    """If ?auth=<token> is present in the URL, restore session_state from it.
    Returns True if auth was restored, False otherwise."""
    qp = st.query_params.get("auth", "")
    if not qp:
        return False
    if qp == _auth_token("admin"):
        st.session_state["site_authenticated"] = True
        st.session_state["site_admin"] = True
        return True
    if qp == _auth_token("viewer"):
        st.session_state["site_authenticated"] = True
        st.session_state["site_admin"] = False
        return True
    # Check page-specific tokens from PAGE_PASSWORDS (password-based flow)
    for _slug in PAGE_PASSWORDS_MAP.values():
        if qp == _auth_token(f"page:{_slug}"):
            st.session_state["site_authenticated"] = True
            st.session_state["site_admin"] = False
            st.session_state["page_lock"] = _slug
            return True
    # Check page-specific tokens from page_email_access.json (email-based flow)
    # — without this, the "Specific Section" login sets a token that nothing
    # can restore on reload, and the user bounces back to the login screen.
    try:
        for _slug in load_page_email_access().keys():
            if qp == _auth_token(f"page:{_slug}"):
                st.session_state["site_authenticated"] = True
                st.session_state["site_admin"] = False
                st.session_state["page_lock"] = _slug
                return True
    except Exception:
        pass
    # Approved beta testers — restores their tracked identity too, so a
    # refresh doesn't drop them to anonymous viewer access. Revoked users'
    # tokens stop matching because only approved records are checked.
    try:
        from dashboard.components.beta_users import list_signups
        for _r in list_signups("approved"):
            _email = _r.get("email", "")
            if _email and qp == _auth_token(f"beta:{_email}"):
                st.session_state["site_authenticated"] = True
                st.session_state["site_admin"]         = False
                st.session_state["site_user"]          = _r.get("name") or _email
                st.session_state["site_user_email"]    = _email
                st.session_state["site_user_id"]       = _r.get("id")
                return True
    except Exception:
        pass
    # Paying dashboard subscribers (Founding / Pro / Professional). Stripe is the record, so
    # a cancelled subscription's link stops working within ten minutes.
    try:
        for _email in _subscriber_emails():
            if qp == _auth_token(f"sub:{_email}"):
                _set_subscriber_session(_email)
                return True
    except Exception:
        pass
    return False


# ── Dashboard subscribers (paid through Stripe on /Subscribe) ───────────────

def _subscriber_emails() -> set:
    """Everyone with Founding, Pro or Professional: active Stripe
    subscriptions, plus any manual grants in data/subscriber_tiers.json."""
    emails = set()
    try:
        from dashboard.components.stripe_integration import active_dashboard_subscribers
        emails |= set(active_dashboard_subscribers())
    except Exception:
        pass
    try:
        from dashboard.components.tiers import _load as _load_tiers
        emails |= {e for e, t in _load_tiers().items()
                   if t in ("pro", "founding", "professional")}
    except Exception:
        pass
    return emails


def subscriber_sign_in_url(email: str) -> str:
    """The subscriber's own sign-in link. It works while they have access."""
    from dashboard.components.stripe_integration import dashboard_url
    email = (email or "").strip().lower()
    return f"{dashboard_url()}/?auth={_auth_token(f'sub:{email}')}"


def _set_subscriber_session(email: str) -> None:
    email = (email or "").strip().lower()
    st.session_state["site_authenticated"] = True
    st.session_state["site_admin"]         = False
    st.session_state["site_user"]          = email
    st.session_state["site_sub_email"]     = email


def sign_in_subscriber(email: str, how: str = "subscriber") -> None:
    """Sign this browser session in as a paying subscriber."""
    email = (email or "").strip().lower()
    _clear_user_session_state()
    _set_subscriber_session(email)
    ip = _get_client_ip()
    _send_login_email(email, "(stripe)", how, ip)
    _log_login(email, how, ip)
    st.query_params["auth"] = _auth_token(f"sub:{email}")


def send_subscriber_sign_in_email(email: str, tier: str = "", welcome: bool = False) -> None:
    """Email a subscriber their sign-in link. Fire-and-forget; silently
    skipped if the Gmail credentials aren't set."""
    gmail_user = _secret("GMAIL_USER", "")
    gmail_pass = _secret("GMAIL_APP_PASSWORD", "")
    email = (email or "").strip().lower()
    if not gmail_user or not gmail_pass or "@" not in email:
        return
    url = subscriber_sign_in_url(email)
    plan = {"founding": "Founding", "pro": "Pro",
            "professional": "Professional"}.get(tier, "")
    opening = (f"Thanks for subscribing to the Macro Manv rates dashboard"
               f"{' (' + plan + ')' if plan else ''}.\n\n" if welcome else
               "Here is your sign-in link for the Macro Manv rates dashboard.\n\n")
    body = (
        opening
        + f"{url}\n\n"
        "Bookmark it. It opens the dashboard signed in as "
        f"{email}, and it keeps working while your subscription is active. "
        "Anyone with the link gets your access, so keep it to yourself. "
        "If you lose it, ask for it again from the Subscribe page.\n\n"
        "To cancel, or for anything else, reply to this email or write to "
        "ratesteam@macromanv.com.\n\n"
        "Macro Manv\n"
    )

    def _send():
        try:
            msg = MIMEText(body)
            msg["Subject"]  = ("Welcome to the Macro Manv rates dashboard" if welcome
                               else "Your Macro Manv dashboard sign-in link")
            msg["From"]     = f"Macro Manv <{gmail_user}>"
            msg["To"]       = email
            msg["Reply-To"] = "ratesteam@macromanv.com"
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as s:
                s.login(gmail_user, gmail_pass)
                s.send_message(msg)
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()


def _desk_app_session() -> bool:
    """The Macro Manv Mac app starts its own copy of the dashboard with MACROMANV_DESK=1, listening only on
    127.0.0.1, so that copy opens as admin with no login. The public site never has the flag, and a request
    must also arrive addressed to this machine."""
    import os
    if os.environ.get("MACROMANV_DESK") != "1":
        return False
    try:
        host = (st.context.headers.get("Host") or "").split(":")[0]
    except Exception:
        return False
    if host in ("localhost", "127.0.0.1"):
        return True
    # The phone's copy (desk_app/desk_server.py) listens on the Mac's Tailscale address only, and opens as
    # admin only for a URL carrying the phone's pairing code. Without the code it is the normal login.
    wants = [os.environ.get("MACROMANV_DESK_TOKEN", "")]
    devices_file = os.environ.get("MACROMANV_DESK_DEVICES", "")
    if devices_file:  # one code per phone or profile (desk_app/desk_server.py devices.json)
        try:
            import json as _json
            with open(devices_file) as f:
                wants += [d.get("code", "") for d in _json.load(f).get("devices", [])]
        except Exception:
            pass
    try:
        got = str(st.query_params.get("desk", "") or "").strip().upper()
    except Exception:
        got = ""
    import hmac as _hmac
    return bool(got) and any(w and _hmac.compare_digest(got, w.strip().upper()) for w in wants)


def ensure_session_auth() -> bool:
    """Sign a fresh session in from what the request carries: an ?auth= token, or the Macro Manv Mac
    app's own copy, which always opens as admin. Called by the sidebar router (dashboard/nav.py) before
    it decides what to list, and by password_gate. Returns whether the session is signed in."""
    if not st.session_state.get("site_authenticated"):
        _restore_auth_from_query_params()
    try:
        if st.query_params.get("stripe_session"):
            # A reader back from Stripe Checkout isn't signed in yet: handle the
            # return here, before the sign-in screen can stop the page.
            _handle_stripe_callback()
    except Exception:
        pass
    if not st.session_state.get("site_authenticated") and _desk_app_session():
        import os
        st.session_state["site_authenticated"] = True
        st.session_state["site_admin"] = True
        st.session_state["desk_session"] = True   # the sidebar shows no Log out on the desk
        if not st.session_state.get("site_user"):
            st.session_state["site_user"] = os.environ.get("MACROMANV_DESK_USER", "Manveer")
    return bool(st.session_state.get("site_authenticated"))


def password_gate() -> None:
    """Block the entire app until the user enters a valid password.

    Accepted passwords:
      • admin password   → full read + write access
      • viewer passwords → read-only access to all pages
      • page passwords   → access to a single page only
      • subscriber email → email-based access to a single page
    """
    # ── 1. Which page is running ─────────────────────────────────────────────
    # dashboard/nav.py records it on every run. The stack lookup is only a
    # fallback: it names the caller, which is controls.py whenever a page
    # reaches the gate through render_sidebar_controls().
    _current_slug = st.session_state.get("_nav_slug", "")
    if not _current_slug:
        try:
            _current_slug = Path(inspect.stack()[1][1]).stem  # e.g. "09_CTA_Positioning"
        except Exception:
            _current_slug = ""

    # ── 2. Restore auth from URL token, or the Mac app's own copy ────────────
    ensure_session_auth()

    # ── 3. If authenticated, enforce page lock then return ───────────────────
    if st.session_state.get("site_authenticated"):
        _lock = st.session_state.get("page_lock", "")
        if _lock and _lock != _current_slug:
            # User is locked to a different page — show restriction screen
            _dname = _lock.split("_", 1)[-1].replace("_", " ") if "_" in _lock else _lock
            st.markdown(
                "<div style='text-align:center;padding-top:80px'>"
                "<h2>🔒 Access Restricted</h2>"
                f"<p style='color:#94a8c9;max-width:420px;margin:8px auto 24px'>"
                f"Your access is limited to the <b>{_dname}</b> page.</p>"
                "</div>",
                unsafe_allow_html=True,
            )
            _c1, _c2, _c3 = st.columns([1, 1, 1])
            with _c2:
                st.page_link(
                    f"views/{_lock}.py",
                    label=f"→ Go to {_dname}",
                    use_container_width=True,
                )
            st.stop()
        return  # authenticated and on the right page

    # ── 4. Not authenticated — sign-in screen ────────────────────────────────
    _render_sign_in()
    st.stop()


# ── Sign-in screen ───────────────────────────────────────────────────────────

_SIGN_IN_CSS = """
<style>
/* No sidebar or sidebar toggle on the sign-in screen */
section[data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="stExpandSidebarButton"] { display: none !important; }
[data-testid="stHeader"] { background: transparent !important; }
[data-testid="stMainBlockContainer"], [data-testid="block-container"] {
    padding-top: 6vh !important;
}

.mm-signin-brand { text-align: center; margin: 0 0 22px; }
.mm-signin-brand img { width: 120px; height: auto; display: inline-block; }
.mm-signin-brand h1 {
    font-size: 26px !important; margin: 18px 0 4px !important;
    letter-spacing: -0.02em !important;
}
.mm-signin-brand p { color: var(--c-text-2, #94a8c9); font-size: 14px; margin: 0; }

/* The form reads as a card */
[data-testid="stForm"] {
    background: var(--c-bg-1, #122340);
    border: 1px solid var(--c-bg-2, #1a3056) !important;
    border-radius: 12px;
    padding: 22px 22px 18px;
    box-shadow: 0 12px 32px rgba(0,0,0,0.28);
}

.mm-signin-or {
    display: flex; align-items: center; gap: 12px;
    color: var(--c-text-3, #6a7e9e); font-size: 12px;
    letter-spacing: 0.08em; text-transform: uppercase;
    margin: 26px 0 12px;
}
.mm-signin-or::before, .mm-signin-or::after {
    content: ""; flex: 1; height: 1px; background: var(--c-bg-2, #1a3056);
}
.mm-signin-foot {
    text-align: center; color: var(--c-text-3, #6a7e9e);
    font-size: 12px; margin-top: 22px;
}
.mm-signin-foot a { color: var(--c-text-2, #94a8c9) !important; text-decoration: none; }
.mm-signin-foot a:hover { color: var(--c-accent, #4fc3f7) !important; }
</style>
"""


def _logo_data_uri() -> str:
    import base64
    p = Path(__file__).parent.parent / "assets" / "mm_logo_dark.png"
    try:
        return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()
    except Exception:
        return ""


def _sign_in_full(username: str, pw: str) -> None:
    """Username + password login: admin, viewer, page password or beta tester."""
    if not username.strip():
        st.error("Enter your name or beta email.")
    elif (ADMIN_PASSWORD and pw == ADMIN_PASSWORD) or (
            ADMIN_BACKUP_CODE and pw == ADMIN_BACKUP_CODE):
        ip = _get_client_ip()
        # Distinguish backup-code logins in the audit email
        # so you see immediately if the recovery path was used.
        _role = ("admin (BACKUP CODE)"
                  if ADMIN_BACKUP_CODE and pw == ADMIN_BACKUP_CODE
                  else "admin")
        _send_login_email(username.strip(), pw, _role, ip)
        _clear_user_session_state()
        st.session_state["site_authenticated"] = True
        st.session_state["site_admin"]         = True
        st.session_state["site_user"]          = username.strip()
        _log_login(username.strip(), _role, ip)
        st.query_params["auth"] = _auth_token("admin")
        _redirect_to_home()
    elif pw and pw in VIEWER_PASSWORDS:
        ip = _get_client_ip()
        _send_login_email(username.strip(), pw, "viewer", ip)
        _clear_user_session_state()
        st.session_state["site_authenticated"] = True
        st.session_state["site_admin"]         = False
        st.session_state["site_user"]          = username.strip()
        _log_login(username.strip(), "viewer", ip)
        st.query_params["auth"] = _auth_token("viewer")
        _redirect_to_home()
    elif pw and pw in PAGE_PASSWORDS_MAP:
        _slug = PAGE_PASSWORDS_MAP[pw]
        ip = _get_client_ip()
        _send_login_email(username.strip(), pw, f"page:{_slug}", ip)
        _clear_user_session_state()
        st.session_state["site_authenticated"] = True
        st.session_state["site_admin"]         = False
        st.session_state["site_user"]          = username.strip()
        st.session_state["page_lock"]          = _slug
        _log_login(username.strip(), f"page:{_slug}", ip)
        st.query_params["auth"] = _auth_token(f"page:{_slug}")
        st.rerun()   # page-specific: stay on the chosen page
    else:
        # Last-resort: try the beta-user store. Username is
        # treated as email when it contains '@'. This is the
        # path approved beta testers use to log in — gives
        # them viewer-equivalent access PLUS turns on
        # activity tracking via st.session_state['site_user_email'].
        _beta_user = None
        if "@" in username:
            try:
                from dashboard.components.beta_users import authenticate as _beta_auth
                _beta_user = _beta_auth(username.strip(), pw)
            except Exception:
                _beta_user = None
        if _beta_user:
            ip = _get_client_ip()
            # Rich beta-login email: login event + activity
            # summary since the user's previous login.
            _send_beta_login_email(_beta_user, "beta", ip)
            _clear_user_session_state()
            st.session_state["site_authenticated"] = True
            st.session_state["site_admin"]         = False
            st.session_state["site_user"]          = (
                _beta_user.get("name") or _beta_user.get("email"))
            # Critical: this enables per-user activity tracking
            st.session_state["site_user_email"]    = _beta_user.get("email")
            st.session_state["site_user_id"]       = _beta_user.get("id")
            _log_login(_beta_user.get("email"), "beta", ip)
            st.query_params["auth"] = _auth_token(
                f"beta:{_beta_user.get('email')}")
            _redirect_to_home()
        else:
            st.error("That name and password don't match.")


def _sign_in_section(page_slug: str, email: str, enabled_pages: dict) -> None:
    """Subscriber-email login to one enabled page."""
    _email_clean = email.strip().lower()
    if "@" not in _email_clean:
        st.error("Enter a valid email address.")
    elif check_email_for_page(_email_clean, page_slug):
        ip = _get_client_ip()
        _send_login_email(_email_clean, "(email)", f"page:{page_slug}", ip)
        _clear_user_session_state()
        st.session_state["site_authenticated"] = True
        st.session_state["site_admin"]         = False
        st.session_state["site_user"]          = _email_clean
        st.session_state["page_lock"]          = page_slug
        _log_login(_email_clean, f"email:{page_slug}", ip)
        st.query_params["auth"] = _auth_token(f"page:{page_slug}")
        st.rerun()   # rerun → password_gate step 3 sends them to the page
    else:
        _pname = enabled_pages.get(page_slug, {}).get("display_name", page_slug)
        st.error(
            f"**{email}** is not on the approved list for **{_pname}**. "
            "Check the address you subscribed with, or subscribe below."
        )


def _render_sign_in() -> None:
    """The signed-out screen: brand, sign-in card, and the way in for
    people who aren't users yet (Beta Signup and Subscribe)."""
    try:
        from dashboard.components.header import inject_global_css
        inject_global_css()
    except Exception:
        pass
    st.markdown(_SIGN_IN_CSS, unsafe_allow_html=True)

    _, col, _ = st.columns([1, 1.15, 1])
    with col:
        _logo = _logo_data_uri()
        st.markdown(
            "<div class='mm-signin-brand'>"
            + (f"<img src='{_logo}' alt='Macro Manv'>" if _logo else "")
            + "<h1>Rates Dashboard</h1>"
            "<p>Sign in to your account</p>"
            "</div>",
            unsafe_allow_html=True,
        )

        _pea = load_page_email_access()
        _enabled_pages = {k: v for k, v in _pea.items() if v.get("enabled")}

        def _full_form() -> None:
            with st.form("site_gate", clear_on_submit=False, border=False):
                username = st.text_input(
                    "Name or beta email", placeholder="Jane Smith or jane@firm.com")
                pw = st.text_input("Password", type="password", placeholder="Password")
                if st.form_submit_button("Sign in", use_container_width=True, type="primary"):
                    _sign_in_full(username, pw)

        if _enabled_pages:
            tab_full, tab_section = st.tabs(["Dashboard", "Single section"])
            with tab_full:
                _full_form()
            with tab_section:
                _page_opts = list(_enabled_pages.keys())
                _fmt = lambda k: _enabled_pages[k]["display_name"]
                with st.form("email_gate", clear_on_submit=False, border=False):
                    _page_slug = st.selectbox("Section", options=_page_opts, format_func=_fmt)
                    _email_in = st.text_input(
                        "Subscriber email",
                        placeholder="you@example.com",
                        help="The address you subscribe to Macro Manv with.",
                    )
                    if st.form_submit_button("Continue", use_container_width=True, type="primary"):
                        _sign_in_section(_page_slug, _email_in, _enabled_pages)
        else:
            _full_form()

        # ── Not a user yet ──────────────────────────────────────────────
        st.markdown("<div class='mm-signin-or'>New to Macro Manv?</div>",
                    unsafe_allow_html=True)
        b1, b2 = st.columns(2)
        with b1:
            if st.button("Apply for the beta", use_container_width=True,
                         icon=":material/how_to_reg:", key="_signin_beta"):
                st.switch_page("views/50_Beta_Signup.py")
        with b2:
            if st.button("Subscribe", use_container_width=True,
                         icon=":material/workspace_premium:", key="_signin_subscribe"):
                st.switch_page("views/52_Subscribe.py")

        st.markdown(
            "<div class='mm-signin-foot'>"
            "<a href='/Methodology' target='_self'>Methodology</a>"
            "&nbsp;&nbsp;·&nbsp;&nbsp;"
            "<a href='/User_Guide' target='_self'>User guide</a>"
            "&nbsp;&nbsp;·&nbsp;&nbsp;"
            "<a href='mailto:ratesteam@macromanv.com'>ratesteam@macromanv.com</a>"
            "</div>",
            unsafe_allow_html=True,
        )


def init_session_state() -> None:
    defaults = {
        "start_date": DEFAULT_START_DATE,
        "end_date":   DEFAULT_END_DATE,
        "use_cache":  True,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val

    # ── Stripe checkout return-URL handler ───────────────────────────────
    # When Stripe completes a payment it redirects to ?stripe_session=cs_xxx.
    # On every render we look for that param and, if present, verify the
    # session with Stripe and flip the user's tier. Idempotent — re-running
    # with the same session_id is a no-op after the first success.
    _handle_stripe_callback()


def _handle_stripe_callback() -> None:
    """Process the ?stripe_session=… query param after a checkout return.

    Silently no-ops if there is no Stripe session in the URL. Surfaces a
    success / error banner at the top of the page when one is present.
    """
    try:
        params = st.query_params
        session_id = params.get("stripe_session")
        if not session_id:
            return
        # Avoid double-processing on rerun by keeping a per-session flag
        flag_key = f"_stripe_processed_{session_id}"
        if st.session_state.get(flag_key):
            return
        from dashboard.components.stripe_integration import process_completion
        result = process_completion(session_id)
        st.session_state[flag_key] = True

        if result.get("ok"):
            _email = result.get("email", "")
            sign_in_subscriber(_email, f"subscriber:{result.get('tier')}")
            st.session_state[flag_key] = True   # sign-in cleared session state
            if result.get("first_time"):
                send_subscriber_sign_in_email(_email, result.get("tier", ""), welcome=True)
            st.success(
                f"🎉 **You're in.** {result.get('message','')}  "
                f"Your sign-in link is on its way to {_email}. Bookmark it "
                "for next time."
            )
        else:
            st.warning(
                f"⏳ Payment received but processing is pending: "
                f"{result.get('message','')}  "
                "If this persists, email ratesteam@macromanv.com — we keep "
                "Stripe receipts and can reconcile manually."
            )

        # Clear the query param so a page refresh doesn't re-trigger
        try:
            new_params = {k: v for k, v in params.items() if k != "stripe_session"}
            st.query_params.clear()
            for k, v in new_params.items():
                st.query_params[k] = v
        except Exception:
            pass
    except Exception:
        # Stripe processing should never crash the page render
        pass


MAX_CACHE_AGE_HOURS = 20.0  # older than this and the next page load refetches


def get_master_df(force_network: bool = False) -> pd.DataFrame:
    """
    Fast path: disk parquet in <100ms, while it is less than MAX_CACHE_AGE_HOURS old.
    Network path: on force_network=True, when there is no cache, or when the cache is stale. A failed fetch
    falls back to the saved prices rather than an empty page.
    """
    if force_network:
        _load_from_disk.clear()
        _load_from_network.clear()
        return _load_from_network(st.session_state.start_date, st.session_state.end_date)

    df = _load_from_disk()
    if not df.empty and (cache_age_hours() < MAX_CACHE_AGE_HOURS or served_from_feed()):
        return df

    # Cache missing or stale: refetch, but fall back to the stale copy if the network fails.
    try:
        fresh = _load_from_network(st.session_state.start_date, st.session_state.end_date)
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning("Network refresh failed, serving cached data: %s", e)
        fresh = pd.DataFrame()
    if fresh is not None and not fresh.empty:
        _load_from_disk.clear()
        return fresh
    return df


def refresh_data() -> None:
    """Force a fresh network fetch — rewrites data/cache/master.parquet
    on disk, then reruns the page so consumers pick up the new data.

    Previously this only cleared the in-memory caches and rerun, which
    meant the next `get_master_df()` call hit `_load_from_disk()` and
    returned the same stale parquet. Now it triggers `force_network=True`
    so the network loader runs and the disk cache is overwritten."""
    _load_from_disk.clear()
    _load_from_network.clear()
    with st.spinner("Pulling fresh prices from Treasury / FRED / ECB…"):
        try:
            get_master_df(force_network=True)
        except Exception as e:
            st.error(f"Refresh failed: {e}")
            return
    st.success("✅ Cache refreshed. Reloading…")
    st.rerun()


def cache_age_str() -> str:
    master = CACHE_DIR / "master.parquet"
    if not master.exists():
        return "no cache"
    age = datetime.now() - datetime.fromtimestamp(master.stat().st_mtime)
    h, m = divmod(int(age.total_seconds()), 3600)
    m //= 60
    return f"{h}h {m}m ago" if h > 0 else f"{m}m ago"


def cache_age_hours() -> float:
    """Cache age in hours (or large number if missing)."""
    master = CACHE_DIR / "master.parquet"
    if not master.exists():
        return 9_999.0
    age = datetime.now() - datetime.fromtimestamp(master.stat().st_mtime)
    return age.total_seconds() / 3600


def render_cache_freshness_banner(stale_hours: float = 24.0) -> None:
    """If the master cache is older than `stale_hours`, render a prominent
    refresh banner. Admin gets an inline button; viewers see a hint."""
    h = cache_age_hours()
    if h < stale_hours:
        return
    age = cache_age_str()
    if is_admin():
        c1, c2 = st.columns([4, 1])
        with c1:
            st.warning(
                f"⚠️ **Market data is {age}** — older than {int(stale_hours)}h. "
                "Click refresh to pull fresh prices from Treasury/FRED/ECB."
            )
        with c2:
            if st.button("🔄 Refresh now", type="primary",
                          use_container_width=True, key="cache_freshness_btn"):
                refresh_data()
    else:
        st.info(
            f"📅 Data shown is from {age}. Admin will refresh shortly. "
            "Numbers are still indicative.",
            icon="ℹ️",
        )
