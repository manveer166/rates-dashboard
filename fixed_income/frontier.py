"""
frontier.py — The forward-swap efficient frontier, rebuilt from first principles on public curves.

A standard sell-side relative-value framework, built here from first principles on the official
fitted curves: the Fed staff Treasury curve, the Bank of England gilt and SONIA OIS curves and the
ECB AAA curve (agent/curves.py). On the three government curves "swaps" are forward rates on that
curve; on the SONIA OIS curve they are forward swap rates proper.

The idea
--------
For every forward-starting rate, 1:1 curve and 1:2:1 fly on the forward curve:

    Expected return  = carry + convexity          (bp of yield a year, for the receiver)
    Risk             = realised vol               (bp a year: 20d, 60d, 120d windows)
    Expected Sharpe  = expected return / risk
    Entry level      = (level − 1y mean) / realised vol     ("z" in units of a year's vol)
    Beta             = slope of the structure's daily moves on the 10y's (120d)

and plot expected return against risk. The trades worth looking at sit on the upper edge (the
efficient frontier): the most expected return for each level of risk. Receivers want the top right of
Sharpe-vs-entry, payers the bottom left.

Carry      over a 3m horizon on an unchanged curve, a forward s×t becomes the (s−3m)×t forward, so a
           receiver earns F(s,t) − F(s−3m,t). Annualised ×4.
Convexity  the receiver of an annual-pay swap is long gamma: over a year it earns
           ½·Γ·σ²/PV01 = σ²·Σ i(1+F)^(−i−1) / Σ (1+F)^(−i) ·1e-4   bp of yield (σ in bp a year);
           the payer pays it.

Iso-vol packages (curve*, fly*) weight each leg so it carries the same realised vol: if 1y10y moves
twice as much as 1y2y, the package is 100k of 1y2y against 50k of 1y10y. Equal-DV01 packages that
straddle very different vols are directional by construction; iso-vol takes most of that out and
finds curves and flies the 1:1 framework never shows.

The opportunity set compares today's best Expected Sharpe with its own history (a sizing gauge), and
the carry-or-convexity read says which part of expected return dominates the best trades.

Two grids. On a published zero curve (forward_book_zero) every maturity is the publisher's own
number, so the grid is the full one: starts 1y to 20y against tails 1y to 20y (4y1y, 15y5y, 10y10y …).
On a par curve with only the benchmark tenors (forward_book: the fallback when the fitted curves are
not there) the grid runs between quoted points only (3y2y, 7y3y, 10y10y …), because anything between
two quoted tenors would be interpolation, and flies inside one gap would show spurious vol and carry.

Sign convention (same as the desk scanner): Level is in bp; "Rcv" gains when the level falls. For a
curve that is the flattener (receive the long leg), for a fly it is receiving the belly.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd

HORIZON = 0.25          # carry horizon in years (3m)
STARTS = [1, 2, 3, 4, 5, 7, 10, 15, 20]     # the full grid, for published zero curves
TAILS = [1, 2, 3, 5, 10, 20]
MIN_START = {"USFED": 2}                    # the Fed curve is fitted without bills: not used under 2y
ROUNDING_BP = {"US": 1.0}                   # Treasury.gov (and FRED) publish par yields rounded to the basis point
MAX_ROUND_SHARE = 0.25                      # a structure is kept only if rounding is at most a quarter of what it moves:
                                            # beyond that the corrected vol is too rough to rank on, and the best-of-many
                                            # Sharpe would simply pick whichever structure the correction flattered most
MAX_CUT = 0.5                               # the most of an observed variance the correction may remove
MAX_T = 30              # longest point on the public curves
MIN_VOL = 5.0           # bp a year: quieter structures are curve-fit artefacts or lost in the bid-offer
VOL_WINDOWS = (20, 60, 120)
Z_WINDOW = 260
BETA_WINDOW = 120
ANNUAL = 252

TENOR_YEARS = {"3M": 0.25, "6M": 0.5, "1Y": 1.0, "2Y": 2.0, "3Y": 3.0, "4Y": 4.0, "5Y": 5.0, "7Y": 7.0,
               "10Y": 10.0, "15Y": 15.0, "20Y": 20.0, "30Y": 30.0}


# ── curves in ──────────────────────────────────────────────────────────────

def curves_from_history(hist: pd.DataFrame, markets=("US", "UK", "EU")) -> dict[str, pd.DataFrame]:
    """The desk's merged history (columns like US_10Y, in %) → {market: DataFrame of tenors}."""
    out = {}
    for m in markets:
        cols = {c.split("_", 1)[1]: c for c in hist.columns
                if c.startswith(m + "_") and c.split("_", 1)[1] in TENOR_YEARS}
        if len([k for k in cols if TENOR_YEARS[k] >= 1]) < 4:
            continue
        df = _printed_days(hist[list(cols.values())].rename(columns={v: k for k, v in cols.items()}))
        if len(df) > 30:
            out[m] = df
    return out


def _printed_days(df: pd.DataFrame) -> pd.DataFrame:
    """Keep only the days the market itself printed (every tenor from 1y up present). No day is carried
    forward: a filled day would be a fake zero move in every vol, and would show the wrong as-of date.
    Tenors under 1y only steer the first stub, so a gap there is filled from the day before."""
    df = df[sorted(df.columns, key=lambda k: TENOR_YEARS[k])]
    core = [c for c in df.columns if TENOR_YEARS[c] >= 1]
    df = df[df[core].notna().all(axis=1)]
    short = [c for c in df.columns if c not in core]
    df = df.drop(columns=[c for c in short if df[c].isna().mean() > 0.5])
    return df.ffill().bfill()


def curves_from_master(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """The dashboard's master frame (US Treasuries as DGS2 … DGS30 or 2Y … 30Y)."""
    dgs = {"DGS1MO": None, "DGS3MO": "3M", "DGS6MO": "6M", "DGS1": "1Y", "DGS2": "2Y", "DGS3": "3Y", "DGS5": "5Y",
           "DGS7": "7Y", "DGS10": "10Y", "DGS20": "20Y", "DGS30": "30Y"}
    cols = {}
    for c in df.columns:
        k = dgs.get(c) if c in dgs else (c if c in TENOR_YEARS else None)
        if k:
            cols[c] = k
    if len(cols) < 4:
        return {}
    sub = df[list(cols)].rename(columns=cols)
    sub = sub.loc[:, ~sub.columns.duplicated()]
    sub = _printed_days(sub)
    return {"US": sub} if len(sub) > 30 else {}


# ── forwards ───────────────────────────────────────────────────────────────

STEP = 0.25
GRID = np.round(np.arange(0, MAX_T + STEP / 2, STEP), 2)   # quarterly discount-factor grid, 0 … 30y


def _interp_matrix(nodes: np.ndarray, query: np.ndarray) -> np.ndarray:
    """Weights W (len(nodes) × len(query)) so that values_at_nodes @ W is the linear interpolation at
    `query`, flat beyond the ends. The same for every date, so a whole history interpolates at once."""
    nodes, query = np.asarray(nodes, float), np.asarray(query, float)
    W = np.zeros((len(nodes), len(query)))
    for j, q in enumerate(query):
        if q <= nodes[0]:
            W[0, j] = 1.0
        elif q >= nodes[-1]:
            W[-1, j] = 1.0
        else:
            i = int(np.searchsorted(nodes, q)) - 1
            a = (q - nodes[i]) / (nodes[i + 1] - nodes[i])
            W[i, j], W[i + 1, j] = 1.0 - a, a
    return W


def _spline_matrix(nodes: np.ndarray, query: np.ndarray) -> np.ndarray:
    """Weights for a natural cubic spline through the nodes (flat beyond the ends). A spline is linear
    in the values it passes through, so one matrix serves every date."""
    x = np.asarray(nodes, float)
    n = len(x)
    if n < 3:
        return _interp_matrix(x, query)
    h = np.diff(x)
    A = np.zeros((n, n))
    B = np.zeros((n, n))
    A[0, 0] = A[-1, -1] = 1.0
    for i in range(1, n - 1):
        A[i, i - 1], A[i, i], A[i, i + 1] = h[i - 1] / 6, (h[i - 1] + h[i]) / 3, h[i] / 6
        B[i, i - 1], B[i, i], B[i, i + 1] = 1 / h[i - 1], -1 / h[i - 1] - 1 / h[i], 1 / h[i]
    Msec = np.linalg.solve(A, B)            # second derivatives = Msec @ y
    W = np.zeros((n, len(query)))
    for j, q in enumerate(np.asarray(query, float)):
        if q <= x[0]:
            W[0, j] = 1.0
            continue
        if q >= x[-1]:
            W[-1, j] = 1.0
            continue
        i = int(np.searchsorted(x, q)) - 1
        a = (x[i + 1] - q) / h[i]
        b = 1.0 - a
        W[i, j] += a
        W[i + 1, j] += b
        W[:, j] += ((a ** 3 - a) * Msec[i] + (b ** 3 - b) * Msec[i + 1]) * h[i] ** 2 / 6
    return W


def discount_grid(par_t: np.ndarray, par_y: np.ndarray) -> np.ndarray:
    """Quarterly discount factors 0 … 30y for every date at once. par_y is (dates × tenors) in
    decimals. The par curve goes through a natural cubic spline (a linear one makes the forward curve
    saw-toothed at every quoted point, and a 3m roll across a kink shows up as fake carry), then each
    quarterly maturity is bootstrapped as an annual-pay par bond with a short first coupon."""
    par_y = np.atleast_2d(par_y)
    C = par_y @ _spline_matrix(par_t, GRID[1:])        # par yield at every quarter point
    D = np.ones((len(par_y), len(GRID)))
    q = int(round(1 / STEP))                            # grid points a year
    for off in range(1, q + 1):                         # stub length 0.25, 0.5, 0.75, 1.0 years
        stub = off * STEP
        acc = None
        for m in range(off, len(GRID), q):
            c = C[:, m - 1]
            if acc is None:
                D[:, m] = 1.0 / (1.0 + c * stub)
                acc = stub * D[:, m]
            else:
                D[:, m] = (1.0 - c * acc) / (1.0 + c)
                acc = acc + D[:, m]
    return D


def forward_rates(D: np.ndarray, start: float, tail: int) -> np.ndarray:
    """Par forward swap rate (decimal), every date, for an annual-pay swap starting in `start` years
    for `tail` years: (DF(s) − DF(s+t)) / Σ DF(s+i). Starts on the quarterly grid."""
    pos = lambda t: int(round(t / STEP))  # noqa: E731
    pay = [pos(start + i) for i in range(1, tail + 1)]
    return (D[:, pos(start)] - D[:, pos(start + tail)]) / D[:, pay].sum(1)


def _gamma_factor(f: np.ndarray, tail: int) -> np.ndarray:
    """Σ i v^(i+1) / Σ v^i with v = 1/(1+f): the receiver's gamma per unit PV01 (years)."""
    i = np.arange(1, tail + 1)[:, None]
    v = 1.0 / (1.0 + np.asarray(f)[None, :])
    return (i * v ** (i + 1)).sum(0) / (v ** i).sum(0)


@dataclass
class ForwardBook:
    market: str
    levels: pd.DataFrame      # forward rates in %, columns "10y5y"
    carry: pd.DataFrame       # receiver carry, bp a year (3m roll ×4)
    gfac: pd.DataFrame        # gamma factor per unit PV01
    spot10: pd.Series         # the market's 10y par yield, % (for beta)
    jac: pd.DataFrame | None = None   # d forward / d quoted par yield (forwards × tenors), for rounded curves
    step_bp: float = 0.0              # the publisher's rounding step, bp (0 = unrounded)

    def noise_day(self, legs: dict) -> float:
        """Rounding noise in a structure's daily change, bp² a day. Rounding to a step h puts independent
        noise of variance h²/12 on every quoted yield; a structure with sensitivity s_k to tenor k then
        carries Σ s_k² h²/12 on its level and twice that on a daily change."""
        if self.jac is None or not self.step_bp:
            return 0.0
        s = sum(self.jac.loc[k] * w for k, w in legs.items())
        return float((s ** 2).sum() * self.step_bp ** 2 / 6.0)

    def clean_var(self, mean_sq: float, legs: dict) -> tuple[float, float]:
        """Mean squared daily change (bp²) with the rounding noise taken out, and the share that was
        rounding. Never takes out more than half (MAX_CUT)."""
        n = self.noise_day(legs)
        if not (mean_sq > 0) or n <= 0:
            return mean_sq, 0.0
        return mean_sq - min(n, MAX_CUT * mean_sq), float(min(n / mean_sq, 1.0))


def forward_book(curve: pd.DataFrame, market: str, step_bp: float = 0.0) -> ForwardBook:
    """Every forward between two quoted points of the curve, every day: level, 3m carry, gamma factor.
    step_bp is the publisher's rounding step (1 for Treasury.gov): with it the book also carries each
    forward's sensitivity to each quoted yield, so vols can be cleaned of rounding noise."""
    tt = np.array([TENOR_YEARS[c] for c in curve.columns])
    D = discount_grid(tt, curve.to_numpy(dtype=float) / 100.0)
    nodes = [int(x) for x in tt if x >= 1 and float(x).is_integer()]
    keys = [(a, b - a) for a, b in combinations(nodes, 2)]
    names = [f"{s}y{t}y" for s, t in keys]
    lv, cr, gf = {}, {}, {}
    for n, (s, t) in zip(names, keys):
        f = forward_rates(D, s, t)
        lv[n] = f * 100.0
        cr[n] = (f - forward_rates(D, s - HORIZON, t)) * 1e4 / HORIZON
        gf[n] = _gamma_factor(f, t)
    idx = curve.index
    spot10 = curve["10Y"] if "10Y" in curve.columns else pd.Series(lv[names[0]], index=idx)
    jac = None
    if step_bp and len(curve):
        # sensitivities on the latest curve, by bumping one quoted yield at a time by 1bp
        y0 = curve.iloc[[-1]].to_numpy(dtype=float) / 100.0
        bump = np.repeat(y0, len(tt) + 1, axis=0)
        bump[np.arange(1, len(tt) + 1), np.arange(len(tt))] += 1e-4
        Db = discount_grid(tt, bump)
        fb = np.array([forward_rates(Db, s, t) for s, t in keys])            # forwards × (base + one bump each)
        jac = pd.DataFrame((fb[:, 1:] - fb[:, [0]]) / 1e-4, index=names, columns=list(curve.columns))
    return ForwardBook(market, pd.DataFrame(lv, index=idx), pd.DataFrame(cr, index=idx),
                       pd.DataFrame(gf, index=idx), spot10, jac, float(step_bp or 0.0))


def forward_book_zero(zero: pd.DataFrame, market: str, starts=STARTS, tails=TAILS) -> ForwardBook:
    """From a published zero curve: continuously compounded yields in %, columns = maturity in years
    on the quarterly grid (agent/curves.py). Discount factors are exact, exp(−z·τ), so every forward
    on the grid is built from the publisher's own points with no interpolation or bootstrap here."""
    z = zero.reindex(columns=GRID[1:]).to_numpy(dtype=float) / 100.0
    D = np.concatenate([np.ones((len(zero), 1)), np.exp(-z * GRID[1:][None, :])], axis=1)
    have = ~np.isnan(z).all(0)
    reach = float(GRID[1:][have].max()) if have.any() else 0.0
    keys = [(s, t) for s in starts for t in tails if s + t <= reach]
    names = [f"{s}y{t}y" for s, t in keys]
    lv, cr, gf = {}, {}, {}
    for n, (s, t) in zip(names, keys):
        f = forward_rates(D, s, t)
        lv[n] = f * 100.0
        cr[n] = (f - forward_rates(D, s - HORIZON, t)) * 1e4 / HORIZON
        gf[n] = _gamma_factor(f, t)
    idx = zero.index
    spot10 = pd.Series(forward_rates(D, 0, 10) * 100.0, index=idx)       # 10y par yield off the same curve
    return ForwardBook(market, pd.DataFrame(lv, index=idx), pd.DataFrame(cr, index=idx),
                       pd.DataFrame(gf, index=idx), spot10)


def is_zero_curve(curve: pd.DataFrame) -> bool:
    return len(curve.columns) > 0 and all(isinstance(c, (int, float, np.integer, np.floating)) for c in curve.columns)


def book_for(curve: pd.DataFrame, market: str) -> ForwardBook:
    """A zero curve (numeric maturities) gets the full grid; a par curve ("2Y", "10Y" …) the benchmark one."""
    if not is_zero_curve(curve):
        return forward_book(curve, market, ROUNDING_BP.get(market, 0.0))
    return forward_book_zero(curve, market, starts=[s for s in STARTS if s >= MIN_START.get(market, 1)])


# ── structures ─────────────────────────────────────────────────────────────

def _parse(name: str) -> tuple[int, int]:
    s, t = name.rstrip("y").split("y")
    return int(s), int(t)


def structures(names: list[str]) -> list[dict]:
    """Outrights, 1:1 curves and 1:2:1 flies on the forward grid.
    Curves: two forwards with the same start (1y2y-1y10y), the same tail up to 10y apart (5y5y-10y5y)
    or back to back (5y5y-10y10y). Flies: three forwards with the same start, three with the same
    tail and evenly spaced starts (2y1y-3y1y-4y1y), or a chain of three back to back."""
    st = [{"name": n, "type": "Outright", "legs": {n: 1.0}} for n in names]
    span = {n: (lambda s_t: (s_t[0], s_t[0] + s_t[1]))(_parse(n)) for n in names}
    by_span = {v: k for k, v in span.items()}
    seen: set = set()

    def add(kind: str, legs: dict, order: list[str]) -> None:
        key = frozenset(legs.items())
        if key not in seen:
            seen.add(key)
            st.append({"name": "-".join(order), "type": kind, "legs": legs})

    for a, b in combinations(names, 2):
        (s1, e1), (s2, e2) = span[a], span[b]
        same_start = s1 == s2 and e1 != e2
        same_tail = (e1 - s1) == (e2 - s2) and 0 < abs(s1 - s2) <= 10
        back = e1 == s2 or e2 == s1
        if same_start or same_tail or back:
            short, long_ = (a, b) if (e1, s1) <= (e2, s2) else (b, a)
            add("Curve", {short: -1.0, long_: 1.0}, [short, long_])
    starts = sorted({s for s, _ in span.values()})
    for s0 in starts:                                                   # same start, three tails
        ends = sorted(e for s, e in span.values() if s == s0)
        for e1, e2, e3 in combinations(ends, 3):
            w1, b, w2 = by_span[(s0, e1)], by_span[(s0, e2)], by_span[(s0, e3)]
            add("Fly", {w1: -1.0, b: 2.0, w2: -1.0}, [w1, b, w2])
    for t0 in sorted({e - s for s, e in span.values()}):                # same tail, evenly spaced starts
        ss = sorted(s for s, e in span.values() if e - s == t0)
        for a, b, c in combinations(ss, 3):
            if b - a == c - b and c - a <= 10:
                w1, m, w2 = by_span[(a, a + t0)], by_span[(b, b + t0)], by_span[(c, c + t0)]
                add("Fly", {w1: -1.0, m: 2.0, w2: -1.0}, [w1, m, w2])
    nodes = sorted({x for v in span.values() for x in v})
    for p0, p1, p2, p3 in combinations(nodes, 4):                       # a chain of three, back to back
        w1, b, w2 = by_span.get((p0, p1)), by_span.get((p1, p2)), by_span.get((p2, p3))
        if w1 and b and w2:
            add("Fly", {w1: -1.0, b: 2.0, w2: -1.0}, [w1, b, w2])
    return st


def _rms_vol(chg_bp: pd.DataFrame | pd.Series, w: int):
    """Realised vol: root mean square of daily changes, annualised."""
    return np.sqrt((chg_bp ** 2).rolling(w).mean() * ANNUAL)


def iso_vol(struct: dict, vol60: pd.Series) -> dict | None:
    """The iso-vol version of a curve or fly: each leg weighted to carry the same realised vol."""
    legs = struct["legs"]
    if struct["type"] == "Curve":
        (short, ws), (long_, wl) = sorted(legs.items(), key=lambda kv: kv[1])
        vs, vl = vol60.get(short), vol60.get(long_)
        if not (vs and vl and vs > 0 and vl > 0):
            return None
        w = {short: -1.0, long_: round(float(vs / vl), 3)}
    elif struct["type"] == "Fly":
        belly = max(legs, key=lambda k: legs[k])
        vb = vol60.get(belly)
        wings = [k for k in legs if k != belly]
        if not vb or any(not vol60.get(k) for k in wings):
            return None
        w = {belly: 2.0, **{k: -round(float(vb / vol60[k]), 3) for k in wings}}
    else:
        return None
    if all(abs(abs(w[k]) - abs(legs[k])) < 0.03 for k in legs):
        return None  # already iso-vol to within 3%
    return {"name": struct["name"] + "*", "type": struct["type"] + "*", "legs": w}


def _combine(df: pd.DataFrame, legs: dict) -> pd.Series:
    return sum(df[k] * w for k, w in legs.items())


# ── the scan ───────────────────────────────────────────────────────────────

def scan(book: ForwardBook, with_iso: bool = True) -> pd.DataFrame:
    """Today's frontier table for one market: every structure with its expected return, risk,
    Expected Sharpe (20d/60d/120d), entry level, beta, carry and convexity split, and whether it
    sits on the efficient frontier."""
    lv_bp = book.levels * 100.0
    chg = lv_bp.diff()
    vols = {w: _rms_vol(chg, w).iloc[-1] for w in VOL_WINDOWS}
    if book.jac is not None and book.step_bp:             # single forwards: take the rounding noise out
        vols = {w: pd.Series({k: float(np.sqrt(book.clean_var(v[k] ** 2 / ANNUAL, {k: 1.0})[0] * ANNUAL)) for k in v.index})
                for w, v in vols.items()}
    gamma = book.gfac.iloc[-1] * vols[60] ** 2 * 1e-4     # receiver convexity, bp a year, per leg
    carry = book.carry.iloc[-1]
    spot_chg = book.spot10.reindex(lv_bp.index).ffill().diff() * 100.0
    sts = structures(list(book.levels.columns))
    if with_iso:
        sts += [x for x in (iso_vol(s, vols[60]) for s in sts if s["type"] in ("Curve", "Fly")) if x]
    rows = []
    for s in sts:
        legs = s["legs"]
        level = _combine(lv_bp, legs)
        d = level.diff()
        ms = {w: float((d.tail(w) ** 2).mean()) for w in VOL_WINDOWS}
        v = {w: float(np.sqrt(book.clean_var(ms[w], legs)[0] * ANNUAL)) for w in VOL_WINDOWS}
        share = book.clean_var(ms[60], legs)[1]
        c = float(sum(carry[k] * w for k, w in legs.items()))
        g = float(sum(gamma[k] * w for k, w in legs.items()))
        e_rcv = c + g
        tail = level.tail(Z_WINDOW)
        z = (level.iloc[-1] - tail.mean()) / v[60] if v[60] > 0 else np.nan
        x = pd.concat([spot_chg, d], axis=1).dropna().tail(BETA_WINDOW)
        beta = float(np.cov(x.iloc[:, 0], x.iloc[:, 1])[0, 1] / x.iloc[:, 0].var()) if len(x) > 20 and x.iloc[:, 0].var() > 0 else np.nan
        side = "Rcv" if e_rcv >= 0 else "Pay"
        rows.append({
            "Market": book.market, "Structure": s["name"], "Type": s["type"],
            "Weights": ", ".join(f"{k} {w:+g}" for k, w in legs.items()),
            "Level": float(level.iloc[-1]), "Carry": c, "Convexity": g, "ERet_Rcv": e_rcv,
            "Vol20": v[20], "Vol60": v[60], "Vol120": v[120],
            "Sharpe_Rcv": e_rcv / v[60] if v[60] > 0 else np.nan,
            "Sharpe20": abs(e_rcv) / v[20] if v[20] > 0 else np.nan,
            "Sharpe60": abs(e_rcv) / v[60] if v[60] > 0 else np.nan,
            "Sharpe120": abs(e_rcv) / v[120] if v[120] > 0 else np.nan,
            "CarryToVol": c / v[60] if v[60] > 0 else np.nan,
            "Z": float(z), "Z_Side": float(z) * (1 if side == "Rcv" else -1),
            "Beta10Y": beta, "Side": side, "Trade": f"{side} {book.market} {s['name']}",
            "ConvexityShare": abs(g) / (abs(c) + abs(g)) if (abs(c) + abs(g)) > 0 else np.nan,
            "RoundShare": share,
            "AsOf": str(level.index[-1].date()),
        })
    out = pd.DataFrame(rows)
    out = out[(out["Vol60"] >= MIN_VOL) & out["ERet_Rcv"].notna() & (out["RoundShare"] <= MAX_ROUND_SHARE)].copy()
    out["ERet"] = out["ERet_Rcv"].abs()
    out["Frontier"] = efficient_frontier(out)
    return out.sort_values("Sharpe60", ascending=False).reset_index(drop=True)


def efficient_frontier(t: pd.DataFrame, risk: str = "Vol60", ret: str = "ERet") -> pd.Series:
    """True for the structures on the upper edge of expected return against risk: no structure with
    less risk has more expected return."""
    order = t[risk].argsort().to_numpy()
    best, flag = -np.inf, np.zeros(len(t), dtype=bool)
    for i in order:
        r = t[ret].iloc[i]
        if np.isfinite(r) and r > best:
            best, flag[i] = r, True
    return pd.Series(flag, index=t.index)


def opportunity_set(book: ForwardBook, months: int = 36, top: int = 5) -> pd.DataFrame:
    """Month-end history of the best Expected Sharpe (60d) across the 1:1 and 1:2:1 universe, to say
    whether today's best trades are rich or thin by their own standards (a sizing gauge)."""
    lv_bp = book.levels * 100.0
    chg = lv_bp.diff()
    vol60 = _rms_vol(chg, 60)
    gamma = book.gfac * vol60 ** 2 * 1e-4
    sts = structures(list(book.levels.columns))
    W = pd.DataFrame(0.0, index=[s["name"] for s in sts], columns=lv_bp.columns)
    for s in sts:
        for k, w in s["legs"].items():
            W.loc[s["name"], k] = w
    lvl = lv_bp @ W.T
    ms = (lvl.diff() ** 2).rolling(60).mean()
    if book.jac is not None and book.step_bp:             # the same rounding correction as the scan
        noise = ((W @ book.jac.reindex(W.columns).fillna(0.0)) ** 2).sum(axis=1) * book.step_bp ** 2 / 6.0
        n = noise.reindex(ms.columns)
        ms = (ms - n).where(ms.ge(n / MAX_ROUND_SHARE, axis=1))   # too much of it rounding: left out, as in the scan
    vol = np.sqrt(ms * ANNUAL)
    e = (book.carry + gamma).fillna(0.0) @ W.T
    sharpe = (e.abs() / vol.where(vol >= MIN_VOL)).replace([np.inf, -np.inf], np.nan)
    try:
        ends = sharpe.resample("ME").last()
    except ValueError:  # pandas before 2.2
        ends = sharpe.resample("M").last()
    ends = ends.dropna(how="all").tail(months)
    out = pd.DataFrame({"Best": ends.max(axis=1), f"Top{top}": ends.apply(lambda r: r.nlargest(top).mean(), axis=1),
                        "Median": ends.median(axis=1)})
    return out


def summary(table: pd.DataFrame, opp: pd.DataFrame | None = None, top: int = 5) -> dict:
    """What the frontier says today, for a note or the dashboard header."""
    if table.empty:
        return {}
    best = table.nlargest(top, "Sharpe60")
    share = float(best["ConvexityShare"].median())
    def plain(v):  # JSON-safe: numpy scalars to Python, floats to 2dp
        if isinstance(v, (bool, np.bool_)):
            return bool(v)
        if isinstance(v, (int, np.integer)):
            return int(v)
        if isinstance(v, (float, np.floating)):
            return round(float(v), 2) if np.isfinite(v) else None
        return v

    out = {"asof": str(table["AsOf"].iloc[0]),
           "best": [{k: plain(v) for k, v in r.items()
                     if k in ("Trade", "Weights", "Level", "Carry", "Convexity", "ERet_Rcv", "Vol60",
                              "Sharpe60", "Z_Side", "Beta10Y", "Frontier")} for r in best.to_dict("records")],
           "convexity_share": round(share, 2),
           "environment": "convexity" if share > 0.5 else "carry",
           "frontier_trades": int(table["Frontier"].sum())}
    if opp is not None and len(opp) > 6:
        now = float(table["Sharpe60"].max())
        hist = opp["Best"].dropna()
        out["opportunity_pctile"] = round(float((hist < now).mean() * 100), 0)
        out["best_sharpe_now"] = round(now, 2)
        out["best_sharpe_median_3y"] = round(float(hist.median()), 2)
    return out


def run(curves: dict[str, pd.DataFrame], with_iso: bool = True, opportunity: bool = True) -> dict:
    """All markets: {'tables': {mkt: DataFrame}, 'opportunity': {mkt: DataFrame}, 'summary': {mkt: dict}}."""
    tables, opps, summ = {}, {}, {}
    for m, cv in curves.items():
        book = book_for(cv, m)
        t = scan(book, with_iso=with_iso)
        o = opportunity_set(book) if opportunity else None
        tables[m], summ[m] = t, summary(t, o)
        if o is not None:
            opps[m] = o
    return {"tables": tables, "opportunity": opps, "summary": summ}
