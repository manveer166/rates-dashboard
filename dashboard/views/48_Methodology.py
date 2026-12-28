"""Page 48 — Methodology.

The honest documentation. Every assumption, every formula, every
limitation. Free public page — readers should be able to audit every
number on the dashboard against this.

If you're considering subscribing and want to know whether the math
holds up, this is the page that answers that question. If you find a
gap or disagree with a choice, that's a feature-request waiting to be
filed.
"""

from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import streamlit as st

from dashboard.components.controls import render_sidebar_controls
from dashboard.components.header import render_page_header
from dashboard.state import init_session_state

# Methodology is intentionally PUBLIC.
# Reasoning: it documents every formula + sign convention used in the
# dashboard. Prospective subscribers + Substack readers can land here
# from the marketing copy and trust the math before they buy. The
# NDA's clause 5 non-use covenant remains the real protection for
# the proprietary parameter values + integration.
st.set_page_config(page_title="Methodology", page_icon="📐", layout="wide")
init_session_state()
render_sidebar_controls(public=True)   # skip the password gate
render_page_header(current="Methodology")

st.title("Methodology")
st.markdown(
    '<p style="color:var(--c-text-2);font-size:15px;margin-top:-4px;'
    'margin-bottom:14px;">'
    "Every formula, every assumption, every known limitation. If you want "
    "to audit a number, start here. Last reviewed: 2026-05-15; section 7 on 2026-12-28."
    "</p>",
    unsafe_allow_html=True,
)

# ── Section index — what's covered + one-line summary ────────────────────
st.markdown(
    """
| § | Section | What it covers |
|---|---|---|
| 1 | **Curve construction** | Tenors, sources (Treasury · FRED · ECB · BoE · JMF), splining |
| 2 | **DV01** | Cash-flow-level — no duration shortcut. Per-leg, per-trade |
| 3 | **Convexity** | ½·C·σ² (yield-bps-equivalent, DV01-normalised) — the 15× bug story |
| 4 | **Carry & rolldown** | Forward-rate carry, rolldown over user-chosen horizon |
| 4b | **Mean reversion** | OU half-life via AR(1) per series; used in z-scoring |
| 5 | **Transaction costs** | Practitioner bid/ask widths · curve & fly bp-equivalence |
| 6 | **Scanner E[Ret]** | Carry + Roll + Convexity − TCost · what every column means |
| 7 | **Backtester P&L** | Four-component daily attribution + sign-convention table |
| 8 | **Regime detector** | K-means on macro inputs · empirical transition matrix |
| 9 | **Composite Score** | How the Analysis ranking blends carry, z-score, regime fit |
"""
)
st.caption(
    "Jump to a section with the sidebar's page nav or "
    "browser-find (Cmd+F). Every formula has a one-line implementation "
    "note pointing at the `fixed_income/` module where it lives."
)
st.divider()


# ── Curve construction ───────────────────────────────────────────────────
st.subheader("1. Curve construction")
st.markdown(
    """
The dashboard treats the **observed FRED constant-maturity Treasury yields**
(DGS1MO, DGS3MO, …, DGS30) as the yields-to-maturity of hypothetical par
bonds at each tenor. The "curve" is the piecewise-linear interpolation
across those points.

**Conventions used throughout:**

- Coupons: **semi-annual** (USD Treasury / swap convention)
- Day-count: **act/365** for analytical purposes (close enough to the
  act/365.25 conventions for research; not used for settlement math)
- Compounding: **semi-annual** in price/yield math; convertible to
  continuous when needed for forward-rate / discount-factor calcs

**What we don't do** (yet):

- No separate **OIS discount curve** — discounting uses the par yield itself
  rather than risk-free SOFR-derived discount factors. For receive/pay
  spreads on swap curves this is mathematically equivalent at the par
  level; for non-par or far-from-par positions, the approximation
  understates the impact of discount-curve curvature.
- No **collateral substitution** / CSA-aware discounting.
- No **on-the-run vs off-the-run** distinction — all benchmark points are
  treated as on-the-run.
"""
)
st.divider()


# ── DV01 ─────────────────────────────────────────────────────────────────
st.subheader("2. DV01 — Dollar Value of an 01")
st.markdown(
    """
DV01 = the dollar P&L of a $1M par-notional position for a 1bp move in
yield. Computed from the full cash-flow schedule, not a duration shortcut.
"""
)
st.latex(r"""
\text{DV01} \;=\; \text{ModDur} \,\cdot\, \text{Price} \,\cdot\, \text{Notional} \,\cdot\, 10^{-4}
""")
st.latex(r"""
\text{ModDur} \;=\; \frac{1}{P}\sum_{i=1}^{N} t_i \cdot \frac{CF_i}{(1 + y/f)^{t_i f}} \;\cdot\; \frac{1}{1 + y/f}
""")
st.markdown(
    """
Where:

- $CF_i$ = the i-th cash flow ($c/f$ per period, plus face on the last)
- $t_i$ = time to that cash flow, in years
- $y$ = yield-to-maturity (the observed par yield at this tenor)
- $f$ = coupon frequency (2 for USD)
- $P$ = bond price (= 100 for a par bond)

Implementation lives in `fixed_income/risk.py::dv01_par()`. The legacy
shortcut `approx_dv01()` is preserved as an alias and resolves to the same
function — there is now **one DV01 path** across the scanner, the
trade builder, the backtester, and the alert generator.
"""
)
st.info(
    "💡 **DV01 sanity check (USD, 4.00% par yields):**  "
    "2Y ≈ $190 / bp · 5Y ≈ $449 / bp · 10Y ≈ $818 / bp · 30Y ≈ $1,738 / bp "
    "per $1M notional."
)
st.divider()


# ── Convexity ────────────────────────────────────────────────────────────
st.subheader("3. Convexity — and where it gets used")
st.markdown(
    """
The second-order yield sensitivity. Long-bond / receiver positions are
**long convexity** (favourable: the price-yield curve is convex); short
bond / payer positions are **short convexity** (unfavourable).
"""
)
st.latex(r"""
C \;=\; \frac{1}{P f^2}\sum_{i=1}^{N} \frac{CF_i \cdot n_i (n_i + 1)}{(1 + y/f)^{\,n_i + 2}}
""")
st.markdown(
    "where $n_i = t_i f$ (period index). The expected annual P&L "
    "contribution from convexity, given annual yield std $\\sigma$, is:"
)
st.latex(r"""
\mathbb{E}[\text{Conv P\&L}] \;=\; \tfrac{1}{2} \cdot C \cdot \sigma^2 \cdot \text{Notional}
""")
st.markdown(
    """
This is what the **scanner adds to expected return** (the `Conv` column).
For a 30Y receiver with annual yield vol ≈ 60 bps, convexity contributes
roughly **+3 bps/yr** to E[Ret] — not huge, but meaningful at the
ranking margin.

**Where convexity shows up:**

- Scanner: included in the `E[Ret]` column for outrights, curves, and
  flies. Fly receivers typically show **negative** convexity (short the
  wings dominates the belly).
- Trade Builder: shown alongside DV01 in the ticket.
- Backtester: P&L now includes a per-leg ½·C·Δy² adjustment on every
  daily mark (see section 7).
- Risk file: `fixed_income/risk.py::convexity_par()`.

**A note on units (history):** Earlier versions of the Analysis page
expressed convexity in **price bps** (`½·C·σ² × 10000`) rather than
**yield-bps-equivalent** (`½·C·σ²·notional / DV01`). Adding price-bps
convexity to yield-bps carry+roll overstated E[Ret] by roughly the
leg's modified duration (≈15× for 30Y, ≈12× for 20Y). All pages now
route through `fi.convexity_pickup_bps` so units are uniform. If you
remember Sharpe scores around 0.9 on long-end outrights — those have
correctly compressed to the 0.2-0.3 region. The screen is honest now.

**Multi-leg convexity (curves & flies):**

For DV01-neutral structures, convexity comes from each leg's own
contribution weighted by its notional. A receive-long / pay-short
DV01-neutral curve has:

$$C_{\\text{net}} = C_{\\text{long}} - C_{\\text{short}} \\cdot \\frac{DV01_{\\text{long}}}{DV01_{\\text{short}}}$$

For a DV01-neutral fly (receive belly, pay equal-DV01 wings):

$$C_{\\text{net}} = C_{\\text{belly}} - C_{w_1} \\cdot \\frac{DV01_b}{2 \\cdot DV01_{w_1}} - C_{w_2} \\cdot \\frac{DV01_b}{2 \\cdot DV01_{w_2}}$$
"""
)
st.divider()


# ── Carry & rolldown ─────────────────────────────────────────────────────
st.subheader("4. Carry & rolldown")
st.markdown(
    """
**Carry** is the P&L you earn from holding a position over time, assuming
the curve doesn't move. **Rolldown** is the P&L from your position rolling
down the curve as time passes.

We use a **forward-rate-based carry**: the implied forward rate at the
horizon (1 month default) minus today's spot rate, weighted by the leg's
duration. This is more accurate than a simple slope proxy because it
correctly handles the term structure of forward rates.

Implementation: `fixed_income/carry_rolldown.py::forward_carry_rolldown()`.
"""
)
st.latex(r"""
\text{Forward rate } f(t_1, t_2) \;=\; \frac{(1 + y(t_2)/f)^{f t_2}}{(1 + y(t_1)/f)^{f t_1}}\bigg|^{1/(f(t_2 - t_1))} - 1
""")
st.markdown(
    """
**Rolldown** is computed as the difference between today's par yield at
tenor $T$ and the interpolated par yield at $(T - \\Delta t)$, where
$\\Delta t$ is the holding period. The curve is held **static** during
rolldown — i.e. it's a deterministic "if the curve doesn't move, this
is what you earn from time passing" calculation.

**In the Backtester**, carry is now **path-dependent**: recomputed every
day from the prevailing curve, not just at entry. This is the right thing
for long backtest windows because a position held through a regime change
earns different daily carry as the curve shape evolves. The daily-carry
chart on the Backtester page shows the path explicitly.

**Funding rate**: we use SOFR (or the current overnight reference) for
all carry calcs. A real desk would use trade-specific repo or collateral
curves. For broad-market screens this is close enough; for size, you'd
want the trade-specific curve.
"""
)
st.divider()


# ── Mean reversion (Ornstein-Uhlenbeck) ──────────────────────────────────
st.subheader("4b. Mean reversion — empirically fitted")
st.markdown(
    """
The previous 50%-per-year heuristic has been replaced with a real
Ornstein-Uhlenbeck fit per trade. We assume each series (an outright
yield, a conventional curve spread, or a fly) follows:
"""
)
st.latex(r"""
dX_t \;=\; \theta\,(\mu - X_t)\,dt \;+\; \sigma\,dW_t
""")
st.markdown(
    """
In discrete time this is an AR(1):
"""
)
st.latex(r"""
X_t \;=\; c + b\,X_{t-1} + \varepsilon_t,\qquad b = e^{-\theta\,\Delta t},\qquad c = \mu\,(1-b)
""")
st.markdown(
    """
We fit $b$ and $c$ by OLS, then derive:

- **Half-life** $= \\ln(2)/\\theta$ — days for a dislocation to halve
- **Long-run mean** $\\mu = c/(1-b)$
- **Expected move over horizon h**: $(\\mu - X_0)(1 - b^h)$

Implementation: `fixed_income/mean_reversion.py::fit_ou()`.

**Visible on the dashboard:**

- **Scanner**: `MR(1m)` column shows expected 1-month mean-reversion bps,
  with sign baked in (positive = good for receiver). `HL(d)` column shows
  the fitted half-life — anything above ~150 days is "barely mean-
  reverting" and should be treated as a weak signal.
- **Trade Decomposition page**: replaces the old `z × stdev × 0.5`
  heuristic. The page tells you both the fitted half-life and the
  regression R² (high R² ⇒ trustworthy fit).

**Caveats:**

- Assumes constant $\\mu$ and $\\theta$. In reality both shift across
  regimes; the [Regime page](/Regime) is where to look at regime-
  conditional behaviour.
- Fitted on the trade's own price history (default 1Y window). Series
  with secular trends will absorb the trend into $\\mu$ — half-life
  >300 days is typically the signal that there's no real reversion in
  the sample.
- The mean-reversion bps is a **one-shot expectation over the horizon**,
  not an annualised flow — don't multiply it by 12.
"""
)
st.divider()


# ── Transaction costs ────────────────────────────────────────────────────
st.subheader("5. Transaction costs")
st.markdown(
    """
Round-trip bid/ask widths applied to the backtester and the scanner's
E[Ret]. Values are **practitioner consensus** for USD on-the-run benchmark
trading circa 2024-26. Off-the-run, end-of-day, or stressed liquidity
periods widen materially. Source: composite of dealer indications and
public TRACE data, not a single licensed feed.
"""
)
import pandas as pd
_tcost_df = pd.DataFrame([
    {"Tenor": "1Y",  "Treasury (bps)": 0.5, "Swap (bps)": 0.25},
    {"Tenor": "2Y",  "Treasury (bps)": 0.5, "Swap (bps)": 0.25},
    {"Tenor": "3Y",  "Treasury (bps)": 0.5, "Swap (bps)": 0.25},
    {"Tenor": "5Y",  "Treasury (bps)": 0.5, "Swap (bps)": 0.25},
    {"Tenor": "7Y",  "Treasury (bps)": 0.7, "Swap (bps)": 0.50},
    {"Tenor": "10Y", "Treasury (bps)": 0.5, "Swap (bps)": 0.25},
    {"Tenor": "20Y", "Treasury (bps)": 1.5, "Swap (bps)": 0.75},
    {"Tenor": "30Y", "Treasury (bps)": 1.5, "Swap (bps)": 0.75},
])
st.caption("One-way bid/ask in bps yield. Round-trip = 2×.")
st.dataframe(_tcost_df.set_index("Tenor"), use_container_width=True)
st.markdown(
    """
**Multi-leg structures:** the per-leg bid/ask in bps yield equivalent adds
linearly under DV01-equivalence — the notional ratios that DV01-match the
legs also bp-equivalence the cost. So a 2s10s round-trip = 2 × (0.5 + 0.5) =
**2 bps** in long-leg yield equivalent; a 2/5/10 fly = 2 × (0.5 + 0.5 + 0.5)
= **3 bps**.

Implementation: `fixed_income/risk.py::bid_ask_bps()`,
`tcost_outright_bps()`, `tcost_curve_bps()`, `tcost_fly_bps()`.
"""
)
st.divider()


# ── Scanner E[Ret] composition ───────────────────────────────────────────
st.subheader("6. Scanner — what `E[Ret]` actually contains")
st.markdown(
    "Each row's expected annualised return (bps/yr) decomposes into "
    "**carry + rolldown + convexity − transaction cost**:"
)
st.latex(
    r"""
    E[\text{Ret}] \;=\;
        \underbrace{(C_{\text{carry}} + C_{\text{rolldown}}) \times 12}_{\text{annualised carry + roll}}
        \;+\; \underbrace{\tfrac{1}{2}\, C\, \sigma^{2}\, N / \text{DV01}}_{\text{convexity pickup}}
        \;-\; \underbrace{\text{round-trip bid/ask}}_{\text{transaction cost}}
    """
)
st.markdown(
    """
Where $\\sigma$ is the **leg yield rvol** (not the spread vol, for
curve/fly trades — see the convexity section for why).

**Sharpe = E[Ret] / annualised vol of the trade's P&L series.**

The `Conv` and `TCost` columns surface the convexity and tcost components
separately so you can see what's driving the ranking. The `E[Ret]` column
shows the **net** (carry + rolldown + convexity − tcost).
"""
)
st.divider()


# ── Backtester P&L composition ───────────────────────────────────────────
st.subheader("7. Backtester — four-component P&L")
st.markdown(
    """
Total P&L decomposes into:

1. **Directional** (linear DV01): $\\text{sign} \\times (level_t - level_{\\text{entry}}) \\times 100$ bps.
   The level is the yield for an outright, long less short for a curve, and twice the belly less the wings
   for a fly. The legs are DV01-matched, so each yield counts one for one.
2. **Carry and roll (path-dependent)**: for each day, the one-year forward less spot from that day's whole
   curve, in bps a year, earned for the calendar days until the next close. A Friday close earns three days.
3. **Convexity (second-order)**: for each leg and each day,
   $\\tfrac{1}{2}\\,C\\,(\\Delta y)^2\\,\\text{notional}$ where $\\Delta y$
   is the leg's yield move from entry. Receivers gain (long bonds are
   convex up); payers lose. Net is positive for typical curve receivers
   (long leg dominates) and **negative for receive-belly flies** because
   the wings — especially long-end wings — short more convexity than
   the belly carries.
4. **Transaction cost**: $-\\text{round-trip bid/ask}$, charged half at
   entry and the remainder at exit.

Each component is shown separately on the page (5-column metric strip),
exported in the CSV under `directional_bps`, `carry_bps`, `convexity_bps`,
`tcost_bps`, `cumulative_pnl_bps`. The Backtester also renders the
**carry path** chart showing how the annualised carry rate evolved
throughout the window.

**Sign conventions (for the convexity term):**

| Trade | Receive direction | Convexity sign |
|---|---|---|
| Outright (any tenor) | long bond | + (always favourable) |
| Curve (receive long / pay short) | net | + (long leg dominates) |
| Curve (steepener: pay long / receive short) | net | − |
| Belly fly (receive belly / pay wings) | net | typically − for long-end wings |

**Corrected on 28 December 2026.** Backtests run before that date were wrong in three ways:

- **Curves and flies** multiplied one leg's yield by the notional ratio between the legs. In a 2s10s trade the
  2-year's move counted about four times over. DV01-matched legs make or lose the same per basis point, so the
  ratio sets the size of each leg and never multiplies its yield. This changes the P&L, the Sharpe and
  sometimes the sign.
- **Carry** was worked out from the trade's own tenors alone. An outright saw a flat curve, so its carry was
  always zero. Curves and flies missed the points between and around their legs. It now uses the whole curve.
- **Weekends** counted as trading days, about 365 a year against the 252 used to annualise. Yearly returns were
  about a third too small and volatility was too low.

Fly convexity and the belly's bid/ask are now in the same unit as the fly itself, one wing's DV01. Re-hedging
daily now earns convexity on each day's move only.

**What's still approximated:**

- No slippage beyond the bid/ask. Real execution at size pays more,
  especially in the long end and during stress.
- Carry is computed on the **swap/Treasury par curve** with SOFR funding,
  not on a trade-specific repo curve. Real repo spreads vary by issue.
- Convexity uses **entry-time** $C$ (locked-in), with $\\Delta y$
  re-evaluated daily. For tighter accuracy at large yield moves you'd
  re-mark $C$ daily too — small effect in practice.
"""
)
st.divider()


# ── Regime detector ──────────────────────────────────────────────────────
st.subheader("8. Regime detector — clustering + empirical transitions")
st.markdown(
    """
The Regime page does:

1. Builds a 4-dimensional feature vector at each historical date: curve
   level (10Y), slope (2s10s), curvature (5Y bullet), and VIX z-score.
2. Standardises the features.
3. Runs **K-means with k=4** to partition history into four clusters.
4. For each cluster, computes the **Sharpe of two archetypes** (5Y outright
   receiver carry, 2s5s10s belly fly) on the dates that belong to that
   cluster.
5. Treats the cluster sequence as an empirical Markov chain — counts
   regime → next-regime transitions and reports persistence (P stay),
   expected duration $(1 - p_{\\text{stay}})^{-1}$, and probability of
   still being in the regime in 1w / 1m / 3m: $p_{\\text{stay}}^N$.

**What this is:**

- A clustering of historical rate states based on observable features.
- A "conditional on this kind of market, here's what's worked" lookup.
- An empirical first-order Markov chain on the cluster sequence —
  enough to answer "how persistent is this regime?" and "where does
  it tend to flip to?"

**What this isn't:**

- Not a full Markov-switching state-space model (Hamilton 1989). A
  proper MS model would estimate cluster means, variances, AND
  transitions jointly with a likelihood function, and the regime
  assignment for each day would be a posterior probability rather
  than a hard label.
- The transition probabilities are computed AFTER the clustering, so
  the clustering algorithm doesn't know about persistence. A trade
  that's near a regime boundary gets a hard label rather than a
  smooth one.
- The Markov property (next regime depends only on today's) is a
  strong assumption. Real regime transitions cluster around macro
  inflection points (Fed pivots, CPI surprises) which the model can't
  see directly.

For research idea-generation this is useful and increasingly
principled. For a risk system or a desk's regime-conditional sizing,
you'd still want a full Markov-switching fit.
"""
)
st.divider()


# ── Known limitations summary ────────────────────────────────────────────
st.subheader("8b. The desk pages: traded swaps, meeting pricing, the basis and rich/cheap")
st.markdown(
    """
**Traded swap curves.** Every swap a US-regulated dealer trades is reported to a repository and published
without names the same day. The dashboard reads DTCC's daily file and keeps new, outright, spot-starting
fixed-float swaps in SOFR, €STR, SONIA and Euribor with no upfront payment. Packages (curves, flies, swap
spreads) are left out because their legs are reported at off-market rates. For each standard tenor, trades more
than 25bp from the day's median are dropped, and the close is the median of the trades in the last three hours
of the local session. A tenor needs three trades to print. A level that sits more than 20bp from the median of
the five days around it is blanked as a bad day. These are executed levels, not quotes and not an official fixing.

**Meeting pricing.** For the Bank of England and the ECB, the rate priced after a meeting is the rate of the
OIS that traded from that decision's effective date to the next one: nothing is fitted. Where no such swap
traded, the BoE path is filled from the Bank's own fitted SONIA curve, assuming the overnight rate steps only
at MPC dates. The Fed path is from fed funds futures: a contract month with no meeting gives the rate outright,
and a month with a meeting on day *d* of *N* solves `avg = (d × before + (N − d) × after) / N` for the rate after.

**Futures basis.** Conversion factors follow CME's formula (the price at which the bond yields 6%, with the
remaining term rounded down to a quarter, or a month for the 2Y and 5Y). For each deliverable bond:
`gross basis = price − CF × futures`; `carry = coupon income − price × repo × days / 360` to the last delivery
day; `net basis = gross basis − carry`; implied repo is the return from buying the bond and delivering it. The
cheapest to deliver has the highest implied repo. The contract's DV01 is that bond's forward DV01 over its
conversion factor.

**Rich / cheap.** A zero curve (natural cubic spline, knots at the auction maturities) is fitted to the dirty
prices of every off-the-run note and bond, weighted by DV01 so the errors are in basis points of yield. A bond's
spread is its yield less the yield the curve gives it. The fit's root-mean-square error is shown on the page:
spreads inside it are noise.
"""
)

st.subheader("9. Known limitations — the honest list")
st.markdown(
    """
| Area | Current implementation | What a top-tier desk would do |
|---|---|---|
| **Discount curve** | Single par curve, semi-annual | Multi-curve OIS, dual-curve discounting |
| **Funding** | SOFR for everything | Trade-specific repo / collateral curves |
| **Carry in backtest** | ✅ Re-marked daily from prevailing curve | Match (already done) |
| **Slippage** | Bid/ask only | Size-impact model, intraday execution slippage |
| **Convexity** | ✅ In scanner E[Ret] AND in backtester daily P&L (per-leg ½·C·Δy² on every mark) | Match (already done) |
| **Regime** | ✅ K-means + empirical Markov transitions | Full Markov-switching / HMM joint fit |
| **Mean reversion** | ✅ Empirical OU fit per pair (was 50% heuristic) | Match (already done) |
| **Cross-currency** | Not modelled | Full xccy basis curves |
| **Bond futures** | ✅ Conversion factors, cheapest to deliver, net basis and implied repo on the Futures Basis page, at one flat financing rate | Term repo by bond, and the delivery options valued |
| **Swap curve** | ✅ Traded SOFR, €STR, SONIA and Euribor levels from DTCC's public swap repository | A dealer composite with live quotes at every tenor |
| **Bond-level relative value** | ✅ Every note and bond against a fitted spline curve on the Rich / Cheap page | Repo specialness and a history of each bond's spread |
| **Implied vol** | MOVE index only | The swaption surface by expiry and tail |

**Bottom line:** this is **research-grade** analytical infrastructure for
rates RV. It is **not** an institutional risk system or a registered
investment advisor's compliance-audited tool. Use it the way a desk uses
internal screens — to filter ideas, ground intuition, and frame trade
construction; not as the final word on execution or P&L.

If you find a math gap or want a specific limitation closed, the
[Feature Request](/Feature_Request) page is the fastest way in.
"""
)
