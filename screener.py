"""
Core screening pipeline:
- Fetch OHLCV + fundamentals via yfinance
- Compute indicators locally
- Apply filters
- Rank by volume ratio
"""

import time
import yfinance as yf
import pandas as pd
import numpy as np
from concurrent.futures import ThreadPoolExecutor, as_completed
from cachetools import TTLCache
from datetime import datetime, timedelta

from indicators import calculate_rsi, calculate_volume_ratio, get_latest_emas, signal_strength
from cboe import get_put_call_ratio
from ticker_list import TICKER_EXCHANGE

# In-memory cache: max 600 entries, TTL 60 seconds
_cache: TTLCache = TTLCache(maxsize=600, ttl=60)

MAX_WORKERS = 5
FETCH_DELAY = 0.3  # seconds between fetches per worker
MAX_RETRIES = 3


def _fetch_ticker_data(ticker: str) -> dict | None:
    """
    Fetch and compute all data for a single ticker.
    Returns a dict of computed fields, or None on failure.
    """
    if ticker in _cache:
        return _cache[ticker]

    for attempt in range(MAX_RETRIES):
        try:
            time.sleep(FETCH_DELAY)
            t = yf.Ticker(ticker)

            # Fetch 1 year of daily history (need 200 days for 200 EMA)
            hist = t.history(period="1y", interval="1d", auto_adjust=True)
            if hist is None or hist.empty or len(hist) < 22:
                return None

            close = hist["Close"]
            volume = hist["Volume"]

            # Compute indicators
            emas = get_latest_emas(close)
            rsi = calculate_rsi(close, 14)
            vol_ratio = calculate_volume_ratio(volume, 20)
            current_price = round(float(close.iloc[-1]), 2)

            # Fetch fundamentals
            info = t.info or {}
            pe = info.get("trailingPE") or info.get("forwardPE")
            market_cap = info.get("marketCap")
            sector = info.get("sector", "N/A")
            exchange = TICKER_EXCHANGE.get(ticker, info.get("exchange", "N/A"))

            # Earnings date
            earnings_date = None
            earnings_badge = ""
            try:
                cal = t.calendar
                if cal is not None and not cal.empty:
                    # calendar is a DataFrame with columns as dates
                    if "Earnings Date" in cal.index:
                        ed_val = cal.loc["Earnings Date"].iloc[0]
                        if pd.notna(ed_val):
                            if hasattr(ed_val, "date"):
                                earnings_date = ed_val.date()
                            else:
                                earnings_date = pd.to_datetime(ed_val).date()
                    elif hasattr(cal, "columns"):
                        # Sometimes returned as columns
                        for col in cal.columns:
                            ed_val = cal[col].get("Earnings Date")
                            if ed_val and pd.notna(ed_val):
                                earnings_date = pd.to_datetime(ed_val).date()
                                break
            except Exception:
                earnings_date = None

            if earnings_date:
                days_to_earnings = (earnings_date - datetime.now().date()).days
                if 0 <= days_to_earnings <= 3:
                    earnings_badge = "⚠️ Earnings Soon"
                earnings_str = str(earnings_date)
            else:
                earnings_str = "N/A"

            # Put/Call ratio (market-wide equity P/C from CBOE)
            pc_ratio = get_put_call_ratio(ticker)

            result = {
                "Ticker": ticker,
                "Exchange": exchange,
                "Sector": sector,
                "Price": current_price,
                "P/E": round(pe, 2) if pe else None,
                "Market Cap ($B)": round(market_cap / 1e9, 2) if market_cap else None,
                "Volume Ratio": vol_ratio,
                "9 EMA": emas.get("ema_9"),
                "21 EMA": emas.get("ema_21"),
                "200 EMA": emas.get("ema_200"),
                "RSI": rsi,
                "Put/Call Ratio": pc_ratio,
                "Next Earnings": earnings_str,
                "Earnings Badge": earnings_badge,
                "_raw_market_cap": market_cap,
                "_raw_pe": pe,
            }

            _cache[ticker] = result
            return result

        except Exception:
            if attempt < MAX_RETRIES - 1:
                time.sleep(2 ** attempt)  # exponential backoff
            else:
                return None

    return None


def _passes_filters(row: dict, filters: dict) -> bool:
    """Apply all filter conditions to a row."""
    pe = row.get("_raw_pe")
    vol_ratio = row.get("Volume Ratio")
    rsi = row.get("RSI")
    market_cap = row.get("_raw_market_cap")
    price = row.get("Price")
    ema_21 = row.get("21 EMA")

    # P/E filter
    if filters.get("pe_enabled", True):
        if pe is None or pe <= 0 or pe >= filters["max_pe"]:
            return False

    # Volume ratio filter
    if vol_ratio is None or np.isnan(vol_ratio) or vol_ratio < filters["min_vol_ratio"]:
        return False

    # RSI filter
    if rsi is None or np.isnan(rsi) or rsi < filters["min_rsi"]:
        return False

    # Market cap filter
    min_cap = filters["min_market_cap"] * 1e9
    if market_cap is None or market_cap < min_cap:
        return False

    # Price > 21 EMA filter
    if filters.get("price_above_ema", True):
        if price is None or ema_21 is None or np.isnan(ema_21) or price <= ema_21:
            return False

    return True


def run_screen(
    tickers: list[str],
    filters: dict,
    progress_callback=None,
) -> list[dict]:
    """
    Main screening function.
    - Fetches data concurrently (max 5 workers)
    - Applies filters
    - Ranks by volume ratio descending
    - Returns list of matched dicts

    progress_callback: callable(current: int, total: int, ticker: str)
    """
    results = []
    total = len(tickers)
    completed = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_ticker = {executor.submit(_fetch_ticker_data, t): t for t in tickers}

        for future in as_completed(future_to_ticker):
            ticker = future_to_ticker[future]
            completed += 1

            if progress_callback:
                progress_callback(completed, total, ticker)

            try:
                data = future.result()
                if data and _passes_filters(data, filters):
                    data["signal"] = signal_strength(
                        {"RSI": data["RSI"], "Volume Ratio": data["Volume Ratio"],
                         "Price": data["Price"], "21 EMA": data["21 EMA"]},
                        filters
                    )
                    results.append(data)
            except Exception:
                pass

    # Rank by Volume Ratio descending
    results.sort(key=lambda r: r.get("Volume Ratio") or 0, reverse=True)
    return results


def format_results(results: list[dict]) -> pd.DataFrame:
    """Convert results list to a clean display DataFrame."""
    if not results:
        return pd.DataFrame()

    rows = []
    for r in results:
        rows.append({
            "Ticker": r.get("Ticker", ""),
            "Exchange": r.get("Exchange", "N/A"),
            "Sector": r.get("Sector", "N/A"),
            "Price ($)": r.get("Price"),
            "P/E": r.get("P/E"),
            "Mkt Cap ($B)": r.get("Market Cap ($B)"),
            "Vol Ratio": r.get("Volume Ratio"),
            "9 EMA": r.get("9 EMA"),
            "21 EMA": r.get("21 EMA"),
            "200 EMA": r.get("200 EMA"),
            "RSI(14)": r.get("RSI"),
            "P/C Ratio": r.get("Put/Call Ratio", "N/A"),
            "Next Earnings": (
                f"{r.get('Next Earnings', 'N/A')} {r.get('Earnings Badge', '')}".strip()
            ),
            "_signal": r.get("signal", "red"),
        })

    return pd.DataFrame(rows)
