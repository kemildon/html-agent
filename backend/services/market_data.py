import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, Any, List


# ─── Data Fetching ────────────────────────────────────────────────────────────

def fetch_stock_data(symbol: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
    """Fetches historical OHLCV data via yfinance."""
    stock = yf.Ticker(symbol)
    df = stock.history(period=period, interval=interval)
    if df.empty:
        raise ValueError(f"No data found for symbol '{symbol}'. Check the ticker.")
    df.dropna(subset=["Close"], inplace=True)
    return df


def fetch_stock_info(symbol: str) -> Dict[str, Any]:
    """Fetches fundamental data: P/E, market cap, sector, beta."""
    try:
        info = yf.Ticker(symbol).info
        return {
            "name":        info.get("longName", symbol),
            "sector":      info.get("sector", "Unknown"),
            "industry":    info.get("industry", "Unknown"),
            "market_cap":  info.get("marketCap", 0),
            "pe_ratio":    info.get("trailingPE", None),
            "beta":        info.get("beta", None),
            "52w_high":    info.get("fiftyTwoWeekHigh", None),
            "52w_low":     info.get("fiftyTwoWeekLow", None),
            "avg_volume":  info.get("averageVolume", None),
        }
    except Exception:
        return {"name": symbol, "sector": "Unknown"}


# ─── Technical Indicators ─────────────────────────────────────────────────────

def calculate_technical_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Adds SMA, EMA, RSI, MACD, Bollinger Bands, and ATR to the DataFrame."""
    close = df["Close"]
    high  = df["High"]
    low   = df["Low"]

    # ── Moving Averages ──
    df["SMA_20"] = close.rolling(window=20).mean()
    df["SMA_50"] = close.rolling(window=50).mean()
    df["EMA_12"] = close.ewm(span=12, adjust=False).mean()
    df["EMA_26"] = close.ewm(span=26, adjust=False).mean()

    # ── RSI (14-period) ──
    delta  = close.diff()
    gain   = delta.where(delta > 0, 0).rolling(window=14).mean()
    loss   = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs     = gain / loss.replace(0, np.nan)
    df["RSI"] = 100 - (100 / (1 + rs))

    # ── MACD ──
    df["MACD"]        = df["EMA_12"] - df["EMA_26"]
    df["Signal_Line"] = df["MACD"].ewm(span=9, adjust=False).mean()
    df["MACD_Hist"]   = df["MACD"] - df["Signal_Line"]

    # ── Bollinger Bands (20-day, 2σ) ──
    sma20           = close.rolling(window=20).mean()
    std20           = close.rolling(window=20).std()
    df["BB_Upper"]  = sma20 + (std20 * 2)
    df["BB_Lower"]  = sma20 - (std20 * 2)
    df["BB_Middle"] = sma20
    df["BB_Width"]  = (df["BB_Upper"] - df["BB_Lower"]) / df["BB_Middle"]

    # ── Average True Range (14-period) for stop-loss sizing ──
    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low  - close.shift()).abs(),
    ], axis=1).max(axis=1)
    df["ATR"] = tr.rolling(window=14).mean()

    return df


# ─── Risk Metrics ─────────────────────────────────────────────────────────────

def calculate_risk_metrics(df: pd.DataFrame) -> Dict[str, float]:
    """Calculates VaR, annualised volatility, Sharpe ratio, and ATR."""
    returns    = df["Close"].pct_change().dropna()
    volatility = float(returns.std() * np.sqrt(252))
    var_95     = float(np.percentile(returns, 5))
    sharpe     = float(returns.mean() / returns.std() * np.sqrt(252)) if returns.std() != 0 else 0.0
    atr        = float(df["ATR"].iloc[-1]) if "ATR" in df.columns else 0.0

    return {
        "volatility":   volatility,
        "var_95":       var_95,
        "sharpe_ratio": round(sharpe, 4),
        "atr":          round(atr, 4),
    }


# ─── Anomaly Detection ────────────────────────────────────────────────────────

def detect_anomalies(df: pd.DataFrame, symbol: str = "") -> List[Dict[str, Any]]:
    """
    Detects:
      - Volume spikes (> mean + 2σ)
      - Price gaps (open vs prior close > 3%)
      - Bollinger breakouts
    Returns a list of anomaly dicts.
    """
    df = calculate_technical_indicators(df)
    anomalies: List[Dict[str, Any]] = []

    # Volume spike
    if "Volume" in df.columns:
        vol_mean = df["Volume"].mean()
        vol_std  = df["Volume"].std()
        vol_threshold = vol_mean + 2 * vol_std
        spikes = df[df["Volume"] > vol_threshold].tail(5)
        for idx, row in spikes.iterrows():
            anomalies.append({
                "type":        "VOLUME_SPIKE",
                "severity":    "HIGH",
                "symbol":      symbol,
                "date":        str(idx)[:10],
                "volume":      int(row["Volume"]),
                "threshold":   int(vol_threshold),
                "description": f"Volume {int(row['Volume']):,} exceeded 2σ threshold of {int(vol_threshold):,}.",
            })

    # Price gaps
    df["Prior_Close"] = df["Close"].shift(1)
    df["Gap_Pct"]     = ((df["Open"] - df["Prior_Close"]) / df["Prior_Close"]).abs()
    gaps = df[df["Gap_Pct"] > 0.03].tail(5)
    for idx, row in gaps.iterrows():
        anomalies.append({
            "type":        "PRICE_GAP",
            "severity":    "MEDIUM",
            "symbol":      symbol,
            "date":        str(idx)[:10],
            "gap_pct":     round(float(row["Gap_Pct"]) * 100, 2),
            "description": f"Price gap of {round(float(row['Gap_Pct'])*100,2)}% detected versus prior close.",
        })

    # Bollinger breakout (last 10 days)
    if "BB_Upper" in df.columns:
        breakouts = df[
            (df["Close"] > df["BB_Upper"]) | (df["Close"] < df["BB_Lower"])
        ].tail(10)
        for idx, row in breakouts.iterrows():
            direction = "above upper band" if row["Close"] > row["BB_Upper"] else "below lower band"
            anomalies.append({
                "type":        "BOLLINGER_BREAKOUT",
                "severity":    "MEDIUM",
                "symbol":      symbol,
                "date":        str(idx)[:10],
                "close":       round(float(row["Close"]), 2),
                "description": f"Price closed {direction} of Bollinger Band (±2σ).",
            })

    return anomalies
