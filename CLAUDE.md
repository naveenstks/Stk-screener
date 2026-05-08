# US Equities Stock Screener — CLAUDE.md

## Project Overview
A real-time US Equities Stock Screener built with Python + yfinance + Streamlit.
Scans the full S&P 500 (NYSE + NASDAQ) with adjustable technical/fundamental filters,
displaying ranked, color-coded, sortable results in a responsive Streamlit UI.

## Run Instructions
```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
# Open: http://localhost:8501
```

## Project Structure
```
stock-screener/
├── app.py              # Main Streamlit app — UI, layout, refresh logic
├── screener.py         # Core fetch, filter, rank pipeline
├── indicators.py       # EMA, RSI, volume calculations (local, not yfinance)
├── ticker_list.py      # Full S&P 500 tickers with exchange labels
├── cboe.py             # CBOE put/call ratio fetcher
├── db.py               # SQLite history log helpers
├── data/
│   └── history.db      # Auto-created on first run
├── requirements.txt
└── CLAUDE.md
```

## Architecture Decisions

### Data Fetching
- `yfinance.download()` batch mode for OHLCV history (6 months daily)
- `yfinance.Ticker().info` for fundamentals (PE, market cap, sector, earnings)
- `ThreadPoolExecutor` max 5 workers for concurrent fetching
- 0.5s sleep per ticker to stay conservative with unofficial API
- Retry logic: 3 attempts with exponential backoff (1s, 2s, 4s)
- TTLCache (cachetools): 60s in-memory cache per ticker

### Indicator Calculations (all local)
- EMA(9), EMA(21), EMA(200): pandas ewm() on daily close prices
- RSI(14): Wilder smoothing method (using ewm with alpha=1/14)
- 20-day avg volume: simple rolling(20).mean()

### Color-Coding Thresholds
- 🟢 GREEN:  RSI > 60 AND Vol Ratio > 3x AND Price > 21 EMA by >1%
- 🟡 YELLOW: RSI 50–60 OR Vol Ratio 2x–3x OR Price just above 21 EMA (<1%)
- 🔴 RED:    Passes all filters but none of the strong signal thresholds

### Put/Call Ratio
- Source: CBOE public data (https://www.cboe.com/us/options/market_statistics/daily/)
- Fetched once per scan session, cached for duration of scan
- Show "N/A" gracefully on fetch failure

### Data Storage
- SQLite at data/history.db (auto-created)
- Table: scan_results (timestamp, ticker, price, pe, vol_ratio, rsi, market_cap, sector)
- Retention: 7 days (older records pruned on each scan)

### Mobile Responsiveness
- st.columns() with responsive ratios throughout
- Sidebar collapses by default on mobile
- Horizontal scroll on results table via st.dataframe()
- Avoid fixed-width containers

## Filter Defaults
| Filter       | Default | UI Control              |
|--------------|---------|-------------------------|
| P/E Ratio    | < 50    | Number input (1–200)    |
| Volume Spike | > 2x    | Slider (1x–10x)         |
| RSI (14)     | > 50    | Slider (1–100)          |
| Market Cap   | > $2B   | Selectbox               |
| Price > EMA  | 21 EMA  | Toggle                  |

## Known Limitations
- yfinance is an unofficial API — data may lag or be unavailable for some tickers
- Put/Call ratio from CBOE may not be available for all S&P 500 tickers
- Scanning 500 tickers takes approximately 4–6 minutes with rate limit delays
- Earnings dates from yfinance may occasionally be stale
