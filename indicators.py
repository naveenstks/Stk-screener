"""
Local indicator calculations — EMA, RSI, Volume Avg.
All computed from raw OHLCV data, no yfinance indicators used.
"""

import pandas as pd
import numpy as np


def calculate_ema(series: pd.Series, period: int) -> pd.Series:
    """Calculate Exponential Moving Average using pandas ewm."""
    return series.ewm(span=period, adjust=False).mean()


def calculate_rsi(series: pd.Series, period: int = 14) -> float:
    """
    Calculate RSI using Wilder's smoothing method.
    Returns the most recent RSI value.
    """
    if len(series) < period + 1:
        return float("nan")

    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    # Wilder smoothing (equivalent to ewm with alpha=1/period)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0, float("nan"))
    rsi = 100 - (100 / (1 + rs))
    return round(float(rsi.iloc[-1]), 2)


def calculate_volume_ratio(volume: pd.Series, lookback: int = 20) -> float:
    """
    Calculate current volume vs N-day average volume ratio.
    Returns ratio as a float (e.g. 2.5 = 2.5x average).
    """
    if len(volume) < lookback + 1:
        return float("nan")
    avg_vol = volume.iloc[-lookback - 1 : -1].mean()
    if avg_vol == 0:
        return float("nan")
    current_vol = volume.iloc[-1]
    return round(float(current_vol / avg_vol), 2)


def get_latest_emas(close: pd.Series) -> dict:
    """
    Returns dict with latest EMA values for periods 9, 21, 200.
    """
    result = {}
    for period in [9, 21, 200]:
        if len(close) >= period:
            ema_series = calculate_ema(close, period)
            result[f"ema_{period}"] = round(float(ema_series.iloc[-1]), 2)
        else:
            result[f"ema_{period}"] = float("nan")
    return result


def signal_strength(row: dict, filters: dict) -> str:
    """
    Determine row color signal based on how strongly filters are exceeded.
    Returns: 'green', 'yellow', or 'red'
    """
    rsi = row.get("RSI", 0) or 0
    vol_ratio = row.get("Volume Ratio", 0) or 0
    price = row.get("Price", 0) or 0
    ema_21 = row.get("21 EMA", 0) or 0

    price_pct_above = ((price - ema_21) / ema_21 * 100) if ema_21 else 0

    strong = (
        rsi > 60
        and vol_ratio > 3.0
        and price_pct_above > 1.0
    )
    borderline = (
        50 <= rsi <= 60
        or 2.0 <= vol_ratio <= 2.5
        or 0 <= price_pct_above <= 1.0
    )

    if strong:
        return "green"
    elif borderline:
        return "yellow"
    else:
        return "red"
