"""
US Equities Stock Screener — Main Streamlit App
Port: 8501 (Streamlit default)
"""

import streamlit as st
import pandas as pd
import time
import io
from datetime import datetime

from ticker_list import TICKERS, TICKER_EXCHANGE
from screener import run_screen, format_results
from db import save_scan_results, load_history, init_db

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="US Equities Screener",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600&family=Syne:wght@400;600;800&display=swap');

:root {
    --green: #00e676;
    --yellow: #ffd600;
    --red: #ff5252;
    --bg: #0d1117;
    --surface: #161b22;
    --border: #30363d;
    --text: #e6edf3;
    --muted: #8b949e;
    --accent: #58a6ff;
}

html, body, [data-testid="stAppViewContainer"] {
    background-color: var(--bg) !important;
    color: var(--text) !important;
    font-family: 'Syne', sans-serif;
}

[data-testid="stSidebar"] {
    background-color: var(--surface) !important;
    border-right: 1px solid var(--border);
}

h1, h2, h3 { font-family: 'Syne', sans-serif; font-weight: 800; }

.metric-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 16px;
    text-align: center;
}
.metric-card .value {
    font-family: 'JetBrains Mono', monospace;
    font-size: 2rem;
    font-weight: 600;
    color: var(--accent);
}
.metric-card .label {
    font-size: 0.75rem;
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.08em;
}

.signal-green  { background-color: rgba(0,230,118,0.12); border-left: 3px solid var(--green); }
.signal-yellow { background-color: rgba(255,214,0,0.10); border-left: 3px solid var(--yellow); }
.signal-red    { background-color: rgba(255,82,82,0.10);  border-left: 3px solid var(--red); }

.badge-earnings {
    display: inline-block;
    background: rgba(255,214,0,0.2);
    border: 1px solid var(--yellow);
    color: var(--yellow);
    border-radius: 4px;
    padding: 1px 6px;
    font-size: 0.72rem;
    font-weight: 600;
}

.status-bar {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.8rem;
    color: var(--muted);
    padding: 6px 0;
}

.countdown {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.85rem;
    color: var(--accent);
}

/* Table styling */
[data-testid="stDataFrame"] {
    border: 1px solid var(--border) !important;
    border-radius: 8px;
    overflow: hidden;
}

/* Scrollable table on mobile */
@media (max-width: 768px) {
    [data-testid="stDataFrame"] { overflow-x: auto; }
    .metric-card .value { font-size: 1.4rem; }
}

/* Sidebar filter labels */
.sidebar-section {
    font-size: 0.7rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    color: var(--muted);
    margin-top: 16px;
    margin-bottom: 4px;
}

div[data-testid="stButton"] button {
    font-family: 'Syne', sans-serif;
    font-weight: 600;
    border-radius: 6px;
}

.watchlist-tag {
    display: inline-block;
    background: rgba(88,166,255,0.15);
    border: 1px solid var(--accent);
    border-radius: 4px;
    padding: 2px 8px;
    margin: 2px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.8rem;
    color: var(--accent);
}
</style>
""", unsafe_allow_html=True)

# ── Session state defaults ────────────────────────────────────────────────────
if "scan_results" not in st.session_state:
    st.session_state.scan_results = []
if "last_scan_time" not in st.session_state:
    st.session_state.last_scan_time = None
if "scan_running" not in st.session_state:
    st.session_state.scan_running = False
if "watchlist" not in st.session_state:
    st.session_state.watchlist = []
if "sort_col" not in st.session_state:
    st.session_state.sort_col = "Vol Ratio"
if "sort_asc" not in st.session_state:
    st.session_state.sort_asc = False
if "custom_tickers" not in st.session_state:
    st.session_state.custom_tickers = list(TICKERS)
if "elapsed" not in st.session_state:
    st.session_state.elapsed = None

init_db()

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 📈 Screener Controls")

    # ── Ticker selection ──
    st.markdown('<div class="sidebar-section">Stock Universe</div>', unsafe_allow_html=True)
    universe_mode = st.radio(
        "Scan mode",
        ["S&P 500 (default)", "Custom tickers"],
        label_visibility="collapsed",
    )

    active_tickers = list(TICKERS)

    if universe_mode == "Custom tickers":
        custom_input = st.text_area(
            "Enter tickers (comma or newline separated)",
            placeholder="AAPL, MSFT, TSLA",
            height=80,
        )
        uploaded = st.file_uploader("Or upload .txt / .csv", type=["txt", "csv"])
        if uploaded:
            content = uploaded.read().decode()
            parsed = [t.strip().upper() for t in content.replace("\n", ",").split(",") if t.strip()]
            active_tickers = parsed
        elif custom_input:
            active_tickers = [t.strip().upper() for t in custom_input.replace("\n", ",").split(",") if t.strip()]

    st.caption(f"{len(active_tickers)} tickers in universe")

    # ── Filters ──
    st.markdown('<div class="sidebar-section">Filters</div>', unsafe_allow_html=True)

    pe_enabled = st.toggle("P/E Ratio filter", value=True)
    max_pe = st.number_input("Max P/E Ratio", min_value=1, max_value=500, value=50, step=1, disabled=not pe_enabled)

    min_vol_ratio = st.slider("Min Volume Ratio (x avg)", min_value=1.0, max_value=10.0, value=2.0, step=0.1)
    min_rsi = st.slider("Min RSI (14)", min_value=1, max_value=99, value=50, step=1)

    cap_options = {"$500M": 0.5, "$1B": 1.0, "$2B": 2.0, "$5B": 5.0, "$10B+": 10.0}
    cap_label = st.selectbox("Min Market Cap", list(cap_options.keys()), index=2)
    min_market_cap = cap_options[cap_label]

    price_above_ema = st.toggle("Price must be above 21 EMA", value=True)

    if st.button("↺ Reset to Defaults", use_container_width=True):
        st.session_state["_reset"] = True
        st.rerun()

    if st.session_state.get("_reset"):
        max_pe = 50
        min_vol_ratio = 2.0
        min_rsi = 50
        cap_label = "$2B"
        min_market_cap = 2.0
        price_above_ema = True
        del st.session_state["_reset"]

    filters = {
        "pe_enabled": pe_enabled,
        "max_pe": max_pe,
        "min_vol_ratio": min_vol_ratio,
        "min_rsi": min_rsi,
        "min_market_cap": min_market_cap,
        "price_above_ema": price_above_ema,
    }

    # ── Refresh settings ──
    st.markdown('<div class="sidebar-section">Auto-Refresh</div>', unsafe_allow_html=True)
    refresh_options = {"Manual only": 0, "Every 1 min": 60, "Every 5 min": 300, "Every 15 min": 900}
    refresh_label = st.selectbox("Interval", list(refresh_options.keys()), index=2)
    refresh_interval = refresh_options[refresh_label]

    # ── Watchlist ──
    st.markdown('<div class="sidebar-section">Watchlist</div>', unsafe_allow_html=True)
    new_watch = st.text_input("Pin a ticker", placeholder="e.g. NVDA").strip().upper()
    if st.button("➕ Add to Watchlist") and new_watch:
        if new_watch not in st.session_state.watchlist:
            st.session_state.watchlist.append(new_watch)

    if st.session_state.watchlist:
        tags_html = "".join(f'<span class="watchlist-tag">{t}</span>' for t in st.session_state.watchlist)
        st.markdown(tags_html, unsafe_allow_html=True)
        if st.button("🗑 Clear Watchlist"):
            st.session_state.watchlist = []

# ── Main Header ───────────────────────────────────────────────────────────────
col_title, col_refresh = st.columns([4, 1])
with col_title:
    st.markdown("# 📊 US Equities Stock Screener")
    st.markdown(
        '<span style="color:#8b949e;font-size:0.85rem;">NYSE + NASDAQ · S&P 500 Universe · Powered by yfinance</span>',
        unsafe_allow_html=True
    )

with col_refresh:
    st.markdown("<br>", unsafe_allow_html=True)
    run_scan = st.button("🔍 Scan Now", type="primary", use_container_width=True)

# ── Scan Logic ────────────────────────────────────────────────────────────────
# Auto-refresh logic
if refresh_interval > 0 and st.session_state.last_scan_time:
    elapsed_since = (datetime.now() - st.session_state.last_scan_time).total_seconds()
    if elapsed_since >= refresh_interval:
        run_scan = True

if run_scan and not st.session_state.scan_running:
    st.session_state.scan_running = True
    scan_tickers = active_tickers

    # Progress UI
    progress_placeholder = st.empty()
    status_placeholder = st.empty()
    bar = progress_placeholder.progress(0)
    start_time = time.time()

    scan_data = {"results": [], "completed": 0}

    def update_progress(current, total, ticker):
        pct = int(current / total * 100)
        bar.progress(pct)
        status_placeholder.markdown(
            f'<div class="status-bar">🔄 Scanning <b>{ticker}</b>... ({current}/{total})</div>',
            unsafe_allow_html=True,
        )

    with st.spinner(""):
        results = run_screen(scan_tickers, filters, progress_callback=update_progress)

    elapsed = round(time.time() - start_time, 1)
    st.session_state.scan_results = results
    st.session_state.last_scan_time = datetime.now()
    st.session_state.elapsed = elapsed
    st.session_state.scan_running = False

    progress_placeholder.empty()
    status_placeholder.empty()

    if results:
        save_scan_results(results)

    st.rerun()

# ── Metrics Row ───────────────────────────────────────────────────────────────
results = st.session_state.scan_results
last_time = st.session_state.last_scan_time

m1, m2, m3, m4 = st.columns(4)
with m1:
    st.markdown(f"""
    <div class="metric-card">
        <div class="value">{len(results)}</div>
        <div class="label">Stocks Matched</div>
    </div>""", unsafe_allow_html=True)
with m2:
    scanned = len(active_tickers) if run_scan else (len(TICKERS) if results else 0)
    st.markdown(f"""
    <div class="metric-card">
        <div class="value">{len(TICKERS)}</div>
        <div class="label">Universe Size</div>
    </div>""", unsafe_allow_html=True)
with m3:
    elapsed_str = f"{st.session_state.elapsed}s" if st.session_state.elapsed else "—"
    st.markdown(f"""
    <div class="metric-card">
        <div class="value">{elapsed_str}</div>
        <div class="label">Scan Duration</div>
    </div>""", unsafe_allow_html=True)
with m4:
    ts = last_time.strftime("%H:%M:%S") if last_time else "Never"
    st.markdown(f"""
    <div class="metric-card">
        <div class="value" style="font-size:1.3rem">{ts}</div>
        <div class="label">Last Scanned</div>
    </div>""", unsafe_allow_html=True)

st.markdown("<br>", unsafe_allow_html=True)

# ── Auto-refresh countdown ────────────────────────────────────────────────────
if refresh_interval > 0 and last_time:
    elapsed_since = (datetime.now() - last_time).total_seconds()
    remaining = max(0, int(refresh_interval - elapsed_since))
    mins, secs = divmod(remaining, 60)
    st.markdown(
        f'<div class="countdown">⏱ Next auto-refresh in: {mins:02d}:{secs:02d}</div>',
        unsafe_allow_html=True,
    )

# ── Results Table ─────────────────────────────────────────────────────────────
if results:
    df = format_results(results)

    # Sorting controls
    sort_cols = [c for c in df.columns if not c.startswith("_")]
    col_sort1, col_sort2 = st.columns([3, 1])
    with col_sort1:
        sort_col = st.selectbox(
            "Sort by",
            sort_cols,
            index=sort_cols.index("Vol Ratio") if "Vol Ratio" in sort_cols else 0,
            label_visibility="collapsed",
        )
    with col_sort2:
        sort_dir = st.radio("Direction", ["↓ Desc", "↑ Asc"], horizontal=True, label_visibility="collapsed")

    sort_asc = sort_dir == "↑ Asc"

    # Sort df
    try:
        df_sorted = df.sort_values(sort_col, ascending=sort_asc, na_position="last")
    except Exception:
        df_sorted = df

    # Color-coded table using st.dataframe with styling
    signal_col = df_sorted.pop("_signal")

    def color_rows(row):
        sig = signal_col.iloc[row.name] if hasattr(row, "name") else "red"
        if sig == "green":
            return ["background-color: rgba(0,230,118,0.10); border-left: 3px solid #00e676"] * len(row)
        elif sig == "yellow":
            return ["background-color: rgba(255,214,0,0.08); border-left: 3px solid #ffd600"] * len(row)
        else:
            return ["background-color: rgba(255,82,82,0.08); border-left: 3px solid #ff5252"] * len(row)

    # Reset index for styling alignment
    df_display = df_sorted.reset_index(drop=True)
    signal_col = signal_col.reset_index(drop=True)

    styled = df_display.style.apply(
        lambda row: (
            ["background-color: rgba(0,230,118,0.10)" if signal_col.iloc[row.name] == "green"
             else "background-color: rgba(255,214,0,0.08)" if signal_col.iloc[row.name] == "yellow"
             else "background-color: rgba(255,82,82,0.08)"] * len(row)
        ),
        axis=1,
    ).format({
        "Price ($)": "${:.2f}",
        "Vol Ratio": "{:.2f}x",
        "RSI(14)": "{:.1f}",
        "9 EMA": "${:.2f}",
        "21 EMA": "${:.2f}",
        "200 EMA": "${:.2f}",
        "P/E": "{:.1f}",
        "Mkt Cap ($B)": "${:.1f}B",
    }, na_rep="N/A")

    st.markdown("### 🎯 Screener Results")
    st.markdown(
        f"**{len(df)}** stocks matched · Sorted by **{sort_col}** {'↑' if sort_asc else '↓'}",
        unsafe_allow_html=False,
    )

    # Color legend
    st.markdown(
        "🟢 Strong signal &nbsp;&nbsp; 🟡 Borderline &nbsp;&nbsp; 🔴 Barely passed",
        unsafe_allow_html=True,
    )

    st.dataframe(styled, use_container_width=True, height=500)

    # ── Export CSV ──
    csv_buf = io.StringIO()
    df_display.to_csv(csv_buf, index=False)
    st.download_button(
        label="⬇️ Export to CSV",
        data=csv_buf.getvalue(),
        file_name=f"screener_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
        mime="text/csv",
    )

elif last_time:
    st.info("No stocks matched the current filter criteria. Try relaxing your filters.")
else:
    st.markdown("""
    <div style="text-align:center;padding:60px 20px;color:#8b949e;">
        <div style="font-size:3rem">📈</div>
        <div style="font-size:1.2rem;font-weight:600;margin-top:12px;">Ready to Scan</div>
        <div style="font-size:0.9rem;margin-top:8px;">Click <b>Scan Now</b> or adjust filters in the sidebar to begin.</div>
    </div>
    """, unsafe_allow_html=True)

# ── Watchlist Results ─────────────────────────────────────────────────────────
if st.session_state.watchlist and results:
    watch_data = [r for r in results if r.get("Ticker") in st.session_state.watchlist]
    if watch_data:
        st.markdown("### 📌 Watchlist Matches")
        watch_df = format_results(watch_data)
        watch_df.pop("_signal", None)
        st.dataframe(watch_df, use_container_width=True)
    else:
        st.markdown("### 📌 Watchlist")
        st.caption("None of your watchlist tickers matched the current filters.")

# ── Historical Log ────────────────────────────────────────────────────────────
with st.expander("🕒 Historical Match Log (Last 7 Days)"):
    history = load_history(days=7)
    if history:
        hist_df = pd.DataFrame(history)
        display_cols = ["scanned_at", "ticker", "exchange", "sector", "price",
                        "pe_ratio", "volume_ratio", "rsi", "signal"]
        hist_df = hist_df[[c for c in display_cols if c in hist_df.columns]]
        hist_df.columns = [c.replace("_", " ").title() for c in hist_df.columns]
        st.dataframe(hist_df, use_container_width=True, height=300)
    else:
        st.caption("No history yet. Run a scan to start logging results.")

# ── Footer ────────────────────────────────────────────────────────────────────
st.markdown("---")
st.markdown(
    '<div style="text-align:center;color:#8b949e;font-size:0.75rem;">'
    "Data via yfinance (unofficial) · Put/Call via CBOE · Not financial advice"
    "</div>",
    unsafe_allow_html=True,
)
