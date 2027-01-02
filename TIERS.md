# Macro Manv — Tier pitches

Plain copy you can drop into Substack, an email funnel, or the dashboard's
upgrade CTA.

---

## 🟢 Free — *Rates intel*

> **Rates intel without a Bloomberg subscription — free forever.**
>
> Live US, EU, UK, and Asian yield curves. Cross-asset context. Real rates
> and breakevens. A morning briefing pulled together with today's top trade
> and the headlines that matter for it. Every week, one curated Trade of the
> Week — its thesis and its running PnL, on the record. The Macro Manv free
> newsletter posts as part of the same subscription.
>
> **Price: $0 forever**
>
> For rates-curious investors who want institutional-quality data without
> paying for it.

**What's included:**
- Free newsletter posts (Substack public)
- All 22 free dashboard pages

---

## 🟡 Substack — *The writing + insight tools*

> **The paid Macro Manv newsletter, plus the 7 semi-pro dashboard pages
> that let you understand what's moving.**
>
> Regression fits, PCA decomposition, correlation, carry/rolldown waterfall,
> the watchlist, auctions, and CTA positioning. Everything you need to
> follow the writing more deeply — without the executable trade tools.
>
> **Price: $15 / month  ·  $150 / year (save 17%)**
>
> For analytical readers who want to *understand* rates moves but don't
> manage live RV positions.

**What's included:**
- Everything in Free
- Paid Substack newsletter (full archive, premium-only posts)
- **7 semi-pro dashboard pages:**
  - 📐 Regression — yields vs macro factor fits
  - 🧮 PCA — curve decomposition (level / slope / curvature)
  - 🔗 Correlation matrix
  - 🧩 Trade Decomposition — carry / rolldown / mean-rev waterfall
  - 📌 Watchlist — pin + live PnL + auto-alerts
  - 🏛️ Auctions — bid-to-cover + weak-flag alerts
  - 📊 CTA Positioning — CFTC commitment-of-traders

---

## 🔵 Pro — *Macro Manv Pro*

> **Research-grade RV analytics, transparent math.**
>
> Every receive/pay outright, curve, and fly ranked by Sharpe — with
> cash-flow-level DV01, forward-rate carry, true second-order convexity,
> and practitioner bid/ask widths baked into expected return. DV01-neutral
> trade construction with a copy-paste ticket. A backtester that decomposes
> P&L into directional, carry, and transaction-cost components. Regime
> clustering that surfaces "what's worked in this kind of market." Every
> formula documented in the Methodology page.
>
> **Price: $99 / month, by card on the dashboard's Subscribe page**
>
> For active rates traders who size positions, not just opinions.

**What's included:**
- Every free and semi-pro dashboard page
- **6 Pro-only trader tools:**
  - 🔍 Trade Scanner — full ranked RV board
  - 🧰 Trade Builder — DV01-neutral leg sizing + ticket
  - 🧪 Backtester — daily PnL / Sharpe / max DD over 5Y history
  - 🧭 Regime detector — carry vs convexity + conditional Sharpe heatmap
  - 🧮 PCA Backtest — mean-reversion strategy on PCs
  - 🌊 Vol Surface — swaption grid + smile
- The newsletter is not included: it's a separate subscription on Substack.

---

## 🟣 Founding — *Pro, price-locked*

> **Pro at $49 a month, locked for 10 years, for the first 100 subscribers.**
>
> Same access as Pro. The rate holds for 10 years while the subscription
> stays continuously active. Direct line to Macro Manv, a direct
> feature-request channel and first look at new pages.
>
> **Price: $49 / month**  ·  Limited to the first 100 subscribers.

**What's included:**
- Everything in Pro
- 🔒 Price locked for 10 years (as long as the subscription stays active)
- 💬 Direct line to Macro Manv — DM me anything (markets, trades, the dashboard)
- ⚡ Direct feature-request channel
- 🚀 First access to new pages before they go live

---

## ★ Professional — *For use at work*

> **The dashboard for one named user who uses it in their job.**
>
> Everything in Pro, plus the six Desk pages: the Desk Monitor, Meeting
> Pricing from traded OIS, Swaps and swap spreads, Futures Basis (cheapest
> to deliver, net basis, implied repo), Rich / Cheap against a fitted curve,
> and My Alerts. Company invoice on request and priority replies from the
> rates team.
>
> **Price: $249 / month, by card on the dashboard's Subscribe page**
>
> For people who use the dashboard for an employer or for clients' money.
> Pro and Founding are for personal use.

**What's included:**
- Everything in Pro
- **6 ★ Desk pages:**
  - 🖥️ Desk Monitor — one screen for the working day
  - 🏛️ Meeting Pricing — Fed, BoE and ECB decisions from traded OIS
  - 🔁 Swaps — traded swap curves and swap spreads
  - ⚖️ Futures Basis — cheapest to deliver, net basis, implied repo
  - 🎯 Rich / Cheap — every note and bond against a fitted curve
  - 🔔 My Alerts — your own levels, firing inside the dashboard
- For use in your job, one named user
- Company invoice on request · priority replies from the rates team

**Preview (from 2 Jan 2027).** The Desk pages are starred, not locked. The
sidebar shows a ★ after each title and a strip on the page says it is open
to every subscriber until 16 January 2027. Nothing locks on that date by
itself: the gate is switched on in `dashboard/components/professional.py`
(`ENFORCED = True`) or with `PROFESSIONAL_GATE = "on"` in the secrets.

---

## 🏛️ Corporate licence

> **Dashboard access for a desk or a firm.**
>
> **Price: £1,000 / month, arranged and invoiced directly with the rates
> team (ratesteam@macromanv.com).**

---

## How upgrades work

- **Two separate subscriptions.** The newsletter (free or paid) lives on
  Substack. The dashboard's Pro, Founding and Professional plans are paid
  by card on the dashboard's Subscribe page, through Stripe.
- **Personal or professional.** Pro and Founding are for personal use by
  one named person. Anyone using the dashboard in their job, for an
  employer or for clients' money, is on Professional. A desk or a team is
  a corporate licence.
- **Instant access.** After payment the reader lands on the dashboard
  signed in and gets a sign-in link by email. Stripe is the record of who
  has paid, so access survives redeploys and ends when the subscription does.
- **Cancel any time.** Email the rates team; access runs to the end of the
  paid month. Cancel the subscription in the Stripe Dashboard.
- **Founding lock.** First 100 subs at $49 a month keep it for 10 years
  while the subscription stays active. After slot 100 it's gone.

---

## Pricing rationale — Simon-Kucher check

Simon-Kucher's method prices from value to the customer, segments before it
sets prices, configures good-better-best tiers, fences discounts so they
can't leak, and checks willingness to pay before launch. Against that:

**1. Price to value, not cost.** The value anchor for an individual rates
trader is institutional RV tooling: a Bloomberg seat runs $2,000+ a month,
and newsletter-plus-tools peers sit at $50–250 (table below). Pro at $99 is
in the lower half of that band — defensible for a new product, with room to
move up once real usage data is in.

**2. Segments and configuration.** Four segments, four offers:
Free (data, builds trust) → Pro $99 (the individual trader) → Professional
$249 (one person using it at work) → Corporate £1,000 (a desk or firm).
Founding is a launch offer, not a tier. Professional fills the gap between
$99 and £1,000: comparable tools price a lone professional at roughly 2.5
to 3.8 times their private rate (TradingView $59.95 → $199.95, Koyfin $79
→ $209–299, SpotGamma $99 → $299, checked 2 Jan 2027).

**3. Fences.** Founding is fenced by seat count (100) and by continuity
(lapse and you lose the rate). Pro and Founding are fenced by use: personal
only, one named user. Professional is fenced by the same single seat, so a
desk can't share one $249 login, and by the Desk pages once their gate is
on. The use rule can't be policed beyond the email domain and an invoice
request, so the Desk pages are what make the split hold.

**4. Anchoring.** Corporate at £1,000 next to Pro at $99 makes Pro read as
the sensible choice; Founding at half of Pro creates the urgency.

**5. What to watch.** Founding is 50% off Pro for a decade. At full take-up
that's $60,000 a year of list revenue given up ($50 × 12 × 100). It buys
early adopters and testimonials; if seats go fast, a 3-year lock or a $69
rate for the next cohort keeps the urgency at lower cost.

**6. Next steps.** Annual billing at roughly two months free (better
retention, cash up front); a GBP price for UK buyers, since US-dollar
billing adds FX friction for a UK audience; ten to fifteen
willingness-to-pay conversations with current readers before any move.

| Comparable | Type | Monthly |
|---|---|---|
| Net Interest | Niche newsletter | $15 |
| Concoda+ / Doomberg | Niche premium newsletter | $20-30 |
| Macro Hive Premium | Newsletter + light tools | $50-60 |
| Bond Vigilantes Pro | Newsletter + scenarios | $50 |
| Hedgeye macro | Newsletter + tools | $125-250 |
| Bloomberg Terminal | Full institutional | $2,000+ |

---

## Counter

- **Free tier:** ~22 dashboard pages, free newsletter
- **Substack tier:** Free + paid newsletter + 7 semi-pro pages
- **Pro tier ($99/mo):** 13 premium dashboard pages
- **Founding tier ($49/mo):** Pro + price lock + early access (first 100 only)
- **Professional tier ($249/mo):** Pro + 6 Desk pages, for use at work (one named user)
- **Corporate licence (£1,000/mo):** team access, arranged directly
- **Total pages built:** 45
- **Owner-only (invisible to subscribers):** 10
