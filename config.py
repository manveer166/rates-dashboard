"""Central configuration for the Rates Dashboard."""

from datetime import datetime, timedelta

# ---------------------------------------------------------------------------
# Default date range
# ---------------------------------------------------------------------------
DEFAULT_END_DATE   = datetime.today().strftime("%Y-%m-%d")
DEFAULT_START_DATE = (datetime.today() - timedelta(days=5 * 365)).strftime("%Y-%m-%d")

# ---------------------------------------------------------------------------
# Treasury yield-curve tenors
# ---------------------------------------------------------------------------
TREASURY_TENORS = {
    "1M":  "DGS1MO",
    "3M":  "DGS3MO",
    "6M":  "DGS6MO",
    "1Y":  "DGS1",
    "2Y":  "DGS2",
    "3Y":  "DGS3",
    "5Y":  "DGS5",
    "7Y":  "DGS7",
    "10Y": "DGS10",
    "20Y": "DGS20",
    "30Y": "DGS30",
}

# Tenor labels in order (for curve plots)
TENOR_LABELS = list(TREASURY_TENORS.keys())

# Tenor in years (for Nelson-Siegel fitting)
TENOR_YEARS = [1/12, 3/12, 6/12, 1, 2, 3, 5, 7, 10, 20, 30]

# Treasury.gov XML field names → our tenor labels
TREASURY_XML_FIELDS = {
    "BC_1MONTH": "1M",
    "BC_3MONTH": "3M",
    "BC_6MONTH": "6M",
    "BC_1YEAR":  "1Y",
    "BC_2YEAR":  "2Y",
    "BC_3YEAR":  "3Y",
    "BC_5YEAR":  "5Y",
    "BC_7YEAR":  "7Y",
    "BC_10YEAR": "10Y",
    "BC_20YEAR": "20Y",
    "BC_30YEAR": "30Y",
}

# ---------------------------------------------------------------------------
# SOFR / swap rates (FRED series)
# ---------------------------------------------------------------------------
SOFR_SERIES = {
    "SOFR":         "SOFR",               # Overnight SOFR
}
# The SOFR swap curve (SOFR_1Y ... SOFR_30Y) is no longer a FRED series: ICE withdrew the ICERATES series
# FRED used to carry. It now comes from traded swaps in DTCC's public repository (data/fetchers/sdr.py),
# together with €STR, SONIA and Euribor swaps (ESTR_*, SONIA_*, EURIBOR_*).

SOFR_TENOR_LABELS  = ["1Y", "2Y", "5Y", "10Y", "30Y"]
SOFR_TENOR_COLUMNS = ["SOFR_1Y", "SOFR_2Y", "SOFR_5Y", "SOFR_10Y", "SOFR_30Y"]

# ---------------------------------------------------------------------------
# Corporate / credit spread series (ICE BofA OAS via FRED)
# ---------------------------------------------------------------------------
CORP_SPREAD_SERIES = {
    "IG_OAS":   "BAMLC0A0CM",    # US Corp Master (all IG)
    "AAA_OAS":  "BAMLC0A1CAAA",
    "AA_OAS":   "BAMLC0A2CAA",
    "A_OAS":    "BAMLC0A3CA",
    "BBB_OAS":  "BAMLC0A4CBBB",
    "HY_OAS":   "BAMLH0A0HYM2",  # US HY Master II
    "BB_OAS":   "BAMLH0A1HYBB",
    "B_OAS":    "BAMLH0A2HYB",
    "CCC_OAS":  "BAMLH0A3HYC",
    "EM_OAS":   "BAMLEMCBPIOAS", # EM Corp
}

# ---------------------------------------------------------------------------
# International government bond yields (FRED - monthly, ffilled to daily)
# ---------------------------------------------------------------------------
INTL_SERIES = {
    # Daily Bund, gilt and JGB yields now come from the Bundesbank, the Bank of England and Japan's
    # Ministry of Finance (data/fetchers/intl.py). The OECD monthly series that used to sit here ran
    # four to six weeks behind. Switzerland has no free daily source, so it stays monthly.
    "CH_10Y":  "IRLTLT01CHM156N",   # Switzerland 10Y (monthly)
    "ECB_RATE": "ECBDFR",           # ECB Deposit Facility Rate (daily)
}

# ---------------------------------------------------------------------------
# FX series (FRED — daily noon buying rates / DXY)
# ---------------------------------------------------------------------------
FX_SERIES = {
    "USD_EUR":  "DEXUSEU",     # USD per 1 EUR (i.e. EURUSD)
    "JPY_USD":  "DEXJPUS",     # JPY per 1 USD (i.e. USDJPY)
    "GBP_USD":  "DEXUSUK",     # USD per 1 GBP (i.e. GBPUSD)
    "CHF_USD":  "DEXSZUS",     # CHF per 1 USD
    "CAD_USD":  "DEXCAUS",     # CAD per 1 USD
    "DXY":      "DTWEXBGS",    # Trade-weighted dollar (broad, goods+services)
}

# ---------------------------------------------------------------------------
# Macro / inflation series
# ---------------------------------------------------------------------------
MACRO_SERIES = {
    "FEDFUNDS":     "FEDFUNDS",   # Effective Fed Funds (monthly avg)
    "EFFR":         "EFFR",       # Daily EFFR
    "DFF":          "DFF",        # Daily Fed Funds (same as EFFR, wider history)
    "TIPS_10Y":     "DFII10",     # 10Y TIPS real yield
    "BREAKEVEN_5Y": "T5YIE",      # 5Y breakeven
    "BREAKEVEN_10Y":"T10YIE",     # 10Y breakeven
    "VIX":          "VIXCLS",     # CBOE VIX
    # MOVE comes from Yahoo (data/fetchers/market.py): FRED no longer carries it.
    "ON_RRP":       "RRPONTSYD",  # ON Reverse Repo (overnight, $bn)
}

# ---------------------------------------------------------------------------
# Spread definitions   (col_a - col_b)
# ---------------------------------------------------------------------------
SPREAD_DEFINITIONS = {
    "2s10s":           ("10Y", "2Y"),
    "5s30s":           ("30Y", "5Y"),
    "3m10y":           ("10Y", "3M"),
    "2s5s":            ("5Y",  "2Y"),
    "1s10s":           ("10Y", "1Y"),
    "Swap Spread 2Y":  ("SOFR_2Y",  "2Y"),
    "Swap Spread 5Y":  ("SOFR_5Y",  "5Y"),
    "Swap Spread 10Y": ("SOFR_10Y", "10Y"),
    "Swap Spread 30Y": ("SOFR_30Y", "30Y"),
    "SOFR-EFFR":       ("SOFR",     "EFFR"),
}

# ---------------------------------------------------------------------------
# Plotly theme
# ---------------------------------------------------------------------------
# Charts: one house template, registered here so every page that passes PLOTLY_THEME gets it. Transparent so the
# chart sits on the page, hairline grid, small type, and a fixed series order (cyan, amber, violet, green, red).
try:
    import plotly.graph_objects as _go
    import plotly.io as _pio

    _desk = _go.layout.Template(_pio.templates["plotly_dark"])
    _desk.layout.update(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, -apple-system, sans-serif", size=11, color="#94a8c9"),
        title=dict(font=dict(size=13, color="#e8eef9"), x=0, xanchor="left"),
        colorway=["#4fc3f7", "#fbbf24", "#a78bfa", "#4ade80", "#f87171", "#fb923c", "#94a8c9"],
        xaxis=dict(gridcolor="rgba(148,168,201,0.10)", linecolor="#1a2a45", zerolinecolor="rgba(148,168,201,0.25)", tickfont=dict(size=10)),
        yaxis=dict(gridcolor="rgba(148,168,201,0.10)", linecolor="#1a2a45", zerolinecolor="rgba(148,168,201,0.25)", tickfont=dict(size=10)),
        legend=dict(font=dict(size=10.5), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor="#0d1829", bordercolor="#1d3152", font=dict(family="JetBrains Mono, Menlo, monospace", size=11, color="#e8eef9")),
        margin=dict(l=8, r=8, t=36, b=8),
    )
    _pio.templates["mm_desk"] = _desk
    PLOTLY_THEME = "mm_desk"
except Exception:  # plotly missing or changed: fall back to the stock dark theme
    PLOTLY_THEME = "plotly_dark"
PRIMARY_COLOR   = "#00D4FF"
SECONDARY_COLOR = "#FF6B6B"
ACCENT_COLOR    = "#FFD93D"
POSITIVE_COLOR  = "#6BCB77"
NEGATIVE_COLOR  = "#FF6B6B"
