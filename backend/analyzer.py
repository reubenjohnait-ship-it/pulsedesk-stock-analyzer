from __future__ import annotations

import logging
import math
import time
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests
import yfinance as yf

# Avoid flooding cloud logs with Yahoo Finance's internal 401 crumb retry messages
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

# Curated popular NSE stocks (Groww favorites / Nifty 50 & Next 50)
POPULAR_STOCKS: List[Dict[str, str]] = [
    {"symbol": "RELIANCE.NS", "name": "Reliance Industries", "sector": "Energy & Telecom"},
    {"symbol": "TCS.NS", "name": "Tata Consultancy Services", "sector": "IT"},
    {"symbol": "HDFCBANK.NS", "name": "HDFC Bank", "sector": "Banking"},
    {"symbol": "INFY.NS", "name": "Infosys", "sector": "IT"},
    {"symbol": "ICICIBANK.NS", "name": "ICICI Bank", "sector": "Banking"},
    {"symbol": "SBIN.NS", "name": "State Bank of India", "sector": "Banking"},
    {"symbol": "BHARTIARTL.NS", "name": "Bharti Airtel", "sector": "Telecom"},
    {"symbol": "ITC.NS", "name": "ITC Limited", "sector": "FMCG"},
    {"symbol": "LT.NS", "name": "Larsen & Toubro", "sector": "Infrastructure"},
    {"symbol": "KOTAKBANK.NS", "name": "Kotak Mahindra Bank", "sector": "Banking"},
    {"symbol": "AXISBANK.NS", "name": "Axis Bank", "sector": "Banking"},
    {"symbol": "HINDUNILVR.NS", "name": "Hindustan Unilever", "sector": "FMCG"},
    {"symbol": "BAJFINANCE.NS", "name": "Bajaj Finance", "sector": "NBFC"},
    {"symbol": "MARUTI.NS", "name": "Maruti Suzuki", "sector": "Auto"},
    {"symbol": "TATAMOTORS.NS", "name": "Tata Motors", "sector": "Auto"},
    {"symbol": "TATASTEEL.NS", "name": "Tata Steel", "sector": "Metals"},
    {"symbol": "SUNPHARMA.NS", "name": "Sun Pharma", "sector": "Pharma"},
    {"symbol": "HCLTECH.NS", "name": "HCL Technologies", "sector": "IT"},
    {"symbol": "WIPRO.NS", "name": "Wipro", "sector": "IT"},
    {"symbol": "NTPC.NS", "name": "NTPC", "sector": "Power"},
    {"symbol": "POWERGRID.NS", "name": "Power Grid Corp", "sector": "Power"},
    {"symbol": "TITAN.NS", "name": "Titan Company", "sector": "Consumer"},
    {"symbol": "ASIANPAINT.NS", "name": "Asian Paints", "sector": "Consumer"},
    {"symbol": "COALINDIA.NS", "name": "Coal India", "sector": "Metals & Mining"},
    {"symbol": "ONGC.NS", "name": "ONGC", "sector": "Energy"},
    {"symbol": "ADANIENT.NS", "name": "Adani Enterprises", "sector": "Conglomerate"},
    {"symbol": "ADANIPORTS.NS", "name": "Adani Ports", "sector": "Infrastructure"},
    {"symbol": "HAL.NS", "name": "Hindustan Aeronautics", "sector": "Defence"},
    {"symbol": "BEL.NS", "name": "Bharat Electronics", "sector": "Defence"},
    {"symbol": "TRENT.NS", "name": "Trent", "sector": "Retail"},
    {"symbol": "JIOFIN.NS", "name": "Jio Financial Services", "sector": "Finance"},
    {"symbol": "M&M.NS", "name": "Mahindra & Mahindra", "sector": "Auto"},
    {"symbol": "ULTRACEMCO.NS", "name": "UltraTech Cement", "sector": "Cement"},
    {"symbol": "JSWSTEEL.NS", "name": "JSW Steel", "sector": "Metals"},
    {"symbol": "DRREDDY.NS", "name": "Dr. Reddy's Labs", "sector": "Pharma"},
    {"symbol": "CIPLA.NS", "name": "Cipla", "sector": "Pharma"},
    {"symbol": "INDIGO.NS", "name": "InterGlobe Aviation", "sector": "Aviation"},
    {"symbol": "ETERNAL.NS", "name": "Eternal (Zomato)", "sector": "Consumer Tech"},
    {"symbol": "ZOMATO.NS", "name": "Zomato (Legacy)", "sector": "Consumer Tech"},
    {"symbol": "DMART.NS", "name": "Avenue Supermarts (DMart)", "sector": "Retail"},
]

SCREENER_SYMBOLS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
    "SBIN.NS", "BHARTIARTL.NS", "ITC.NS", "LT.NS", "AXISBANK.NS",
    "KOTAKBANK.NS", "HINDUNILVR.NS", "BAJFINANCE.NS", "MARUTI.NS",
    "TATASTEEL.NS", "SUNPHARMA.NS", "HCLTECH.NS", "NTPC.NS", "TITAN.NS",
    "HAL.NS", "BEL.NS", "M&M.NS", "COALINDIA.NS", "TRENT.NS",
]

VALID_PERIOD_INTERVAL: Dict[str, Tuple[str, str]] = {
    "5d": ("5d", "15m"),
    "1mo": ("1mo", "1h"),
    "3mo": ("3mo", "1d"),
    "6mo": ("6mo", "1d"),
    "1y": ("1y", "1d"),
    "2y": ("2y", "1d"),
    "5y": ("5y", "1wk"),
}

_cache_lock = threading.Lock()
_analysis_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_info_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_info_blocked_until: float = 0.0
_screener_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])

ANALYSIS_TTL_SEC = 180   # 3 minutes
INFO_TTL_SEC = 1800      # 30 minutes
INFO_COOLDOWN_SEC = 600  # 10 minutes cooldown if Yahoo blocks cloud IP (401 Crumb)
SCREENER_TTL_SEC = 300   # 5 minutes


def _safe_float(val: Any, default: Optional[float] = None) -> Optional[float]:
    if val is None:
        return default
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def _round_opt(val: Any, ndigits: int = 2) -> Optional[float]:
    f = _safe_float(val)
    return round(f, ndigits) if f is not None else None


def normalize_symbol(raw: str, exchange: str = "NS") -> str:
    sym = raw.strip().upper().replace(" ", "")
    if not sym:
        return "RELIANCE.NS"
    if sym.endswith(".NS") or sym.endswith(".BO") or sym.startswith("^"):
        return sym
    if exchange == "US":
        return sym
    suffix = ".BO" if exchange == "BO" else ".NS"
    return f"{sym}{suffix}"


def _format_time_key(ts: pd.Timestamp, is_intraday: bool):
    if is_intraday:
        # Lightweight charts uses unix seconds for intraday bars
        if ts.tzinfo is not None:
            return int(ts.timestamp())
        return int(ts.tz_localize("UTC").timestamp())
    return ts.strftime("%Y-%m-%d")


def _compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50.0)


def _compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high_low = df["High"] - df["Low"]
    high_close = (df["High"] - df["Close"].shift(1)).abs()
    low_close = (df["Low"] - df["Close"].shift(1)).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def _detect_swing_points(df: pd.DataFrame, window: int = 5) -> Tuple[List[int], List[int]]:
    n = len(df)
    lows = df["Low"].values
    highs = df["High"].values
    swing_lows: List[int] = []
    swing_highs: List[int] = []
    if n < window * 2 + 1:
        return swing_lows, swing_highs

    for i in range(window, n - window):
        left_l = lows[i - window : i]
        right_l = lows[i + 1 : i + window + 1]
        if lows[i] <= left_l.min() and lows[i] <= right_l.min():
            swing_lows.append(i)

        left_h = highs[i - window : i]
        right_h = highs[i + 1 : i + window + 1]
        if highs[i] >= left_h.max() and highs[i] >= right_h.max():
            swing_highs.append(i)

    return swing_lows, swing_highs


def _cluster_levels(prices: List[float], current_price: float, tolerance: float = 0.018) -> Tuple[List[float], List[float]]:
    if not prices:
        return [], []
    sorted_p = sorted(prices)
    clusters: List[List[float]] = [[sorted_p[0]]]
    for p in sorted_p[1:]:
        if abs(p - np.mean(clusters[-1])) / np.mean(clusters[-1]) <= tolerance:
            clusters[-1].append(p)
        else:
            clusters.append([p])

    # Weight clusters by number of touches
    scored = [(float(np.mean(c)), len(c)) for c in clusters]
    supports = [p for p, _ in sorted([x for x in scored if x[0] < current_price * 0.995], key=lambda x: (-x[1], current_price - x[0]))]
    resistances = [p for p, _ in sorted([x for x in scored if x[0] > current_price * 1.005], key=lambda x: (-x[1], x[0] - current_price))]

    # Keep top 2 closest strong levels each
    supports = sorted(supports[:3], reverse=True)[:2]
    resistances = sorted(resistances[:3])[:2]
    return [round(x, 2) for x in supports], [round(x, 2) for x in resistances]


def _calculate_verdict(score: float) -> Dict[str, str]:
    if score >= 75:
        return {"label": "STRONG BUY ZONE", "tier": "buy", "short": "Strong Buy"}
    if score >= 60:
        return {"label": "ACCUMULATE / WATCH", "tier": "watch", "short": "Accumulate"}
    if score >= 45:
        return {"label": "HOLD / NEUTRAL", "tier": "neutral", "short": "Neutral"}
    return {"label": "CAUTION / AVOID", "tier": "avoid", "short": "Avoid"}


def _safe_fetch_info(ticker: yf.Ticker, symbol: str) -> Dict[str, Any]:
    """Fetch company fundamentals with caching & cloud-IP 401 circuit breaker."""
    global _info_blocked_until
    now = time.time()
    with _cache_lock:
        cached = _info_cache.get(symbol)
        if cached and (now - cached[0]) < INFO_TTL_SEC:
            return cached[1]
        if now < _info_blocked_until:
            return {}

    info: Dict[str, Any] = {}
    try:
        raw = ticker.info
        if isinstance(raw, dict) and raw:
            # Verify we actually got real fields (Yahoo returns stub/empty on 401)
            has_real = any(
                raw.get(k) is not None
                for k in ("shortName", "longName", "trailingPE", "marketCap", "returnOnEquity", "sector")
            )
            if has_real:
                info = raw
    except Exception:
        info = {}

    with _cache_lock:
        if info:
            _info_cache[symbol] = (now, info)
        else:
            # Temporarily pause info retries to prevent 401 spam on cloud hosts (e.g. Render)
            _info_blocked_until = now + INFO_COOLDOWN_SEC
    return info


def _fetch_history_and_info(symbol: str, period: str, interval: str, fetch_info: bool = True):
    ticker = yf.Ticker(symbol)
    hist = ticker.history(period=period, interval=interval, auto_adjust=False)
    if hist is None or hist.empty:
        return None, {}
    hist = hist.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    if hist.empty:
        return None, {}
    # Always fetch 1y daily for robust technical context (SMA200, S/R, score) if requested period is shorter
    if period in ("5d", "1mo", "3mo", "6mo"):
        context_hist = ticker.history(period="1y", interval="1d", auto_adjust=False)
        if context_hist is not None and not context_hist.empty:
            context_hist = context_hist.dropna(subset=["Open", "High", "Low", "Close"]).copy()
        else:
            context_hist = hist
    else:
        context_hist = hist

    info = _safe_fetch_info(ticker, symbol) if fetch_info else {}
    return (hist, context_hist), info


def _enrich_indicators(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["EMA20"] = out["Close"].ewm(span=20, adjust=False).mean()
    out["SMA50"] = out["Close"].rolling(window=50, min_periods=1).mean()
    out["SMA200"] = out["Close"].rolling(window=200, min_periods=1).mean()
    out["RSI"] = _compute_rsi(out["Close"], 14)

    ema12 = out["Close"].ewm(span=12, adjust=False).mean()
    ema26 = out["Close"].ewm(span=26, adjust=False).mean()
    out["MACD"] = ema12 - ema26
    out["MACD_Signal"] = out["MACD"].ewm(span=9, adjust=False).mean()
    out["MACD_Hist"] = out["MACD"] - out["MACD_Signal"]

    bb_mid = out["Close"].rolling(window=20, min_periods=1).mean()
    bb_std = out["Close"].rolling(window=20, min_periods=1).std().fillna(0.0)
    out["BB_Upper"] = bb_mid + 2 * bb_std
    out["BB_Lower"] = bb_mid - 2 * bb_std

    out["ATR"] = _compute_atr(out, 14)
    out["Vol_MA20"] = out["Volume"].rolling(window=20, min_periods=1).mean()
    return out


def _generate_markers(df: pd.DataFrame, is_intraday: bool) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Generate clean auto-markers on the chart without overcrowding."""
    n = len(df)
    window = 4 if n < 80 else (5 if n < 200 else 7)
    swing_lows, swing_highs = _detect_swing_points(df, window=window)

    raw_events: List[Tuple[int, Dict[str, Any], Dict[str, Any]]] = []
    used_indices: Dict[int, str] = {}

    times = [_format_time_key(ts, is_intraday) for ts in df.index]
    date_labels = [
        ts.strftime("%d %b %H:%M") if is_intraday else ts.strftime("%d %b %Y")
        for ts in df.index
    ]

    closes = df["Close"].values
    opens = df["Open"].values
    lows = df["Low"].values
    highs = df["High"].values
    rsi = df["RSI"].values
    sma50 = df["SMA50"].values
    sma200 = df["SMA200"].values
    macd = df["MACD"].values
    macd_sig = df["MACD_Signal"].values
    vol = df["Volume"].values
    vol_ma = df["Vol_MA20"].values

    # Priority 1: Golden Cross / Death Cross (strong trend shifts)
    if n > 205:
        for i in range(201, n):
            prev_diff = sma50[i - 1] - sma200[i - 1]
            curr_diff = sma50[i] - sma200[i]
            if prev_diff <= 0 and curr_diff > 0:
                m = {
                    "time": times[i],
                    "position": "belowBar",
                    "color": "#f59e0b",
                    "shape": "arrowUp",
                    "text": "GOLDEN X",
                }
                raw_events.append((i, m, {
                    "type": "bullish",
                    "tag": "Golden Cross",
                    "date": date_labels[i],
                    "price": round(float(closes[i]), 2),
                    "reason": "50-DMA crossed above 200-DMA — classic long-term bullish shift.",
                }))
                used_indices[i] = "cross"
            elif prev_diff >= 0 and curr_diff < 0:
                m = {
                    "time": times[i],
                    "position": "aboveBar",
                    "color": "#f97316",
                    "shape": "arrowDown",
                    "text": "DEATH X",
                }
                raw_events.append((i, m, {
                    "type": "bearish",
                    "tag": "Death Cross",
                    "date": date_labels[i],
                    "price": round(float(closes[i]), 2),
                    "reason": "50-DMA dropped below 200-DMA — long-term trend weakening.",
                }))
                used_indices[i] = "cross"

    # Priority 2: Swing Low Buy Zones & Swing High Sell Zones
    min_gap = max(5, n // 26)
    last_buy = -min_gap
    for i in swing_lows:
        if i in used_indices or (i - last_buy) < min_gap:
            continue
        is_oversold = rsi[i] < 40
        tag = "BUY ZONE" if is_oversold else "SUPPORT"
        m = {
            "time": times[i],
            "position": "belowBar",
            "color": "#10b981",
            "shape": "arrowUp",
            "text": tag,
        }
        raw_events.append((i, m, {
            "type": "bullish",
            "tag": "RSI Oversold Bounce" if is_oversold else "Swing Support Bounce",
            "date": date_labels[i],
            "price": round(float(lows[i]), 2),
            "reason": (
                f"Price bounced off swing low with RSI at {rsi[i]:.1f} (oversold dip)."
                if is_oversold
                else "Buyers defended this swing low — key demand zone."
            ),
        }))
        used_indices[i] = "buy"
        last_buy = i

    last_sell = -min_gap
    for i in swing_highs:
        if i in used_indices or (i - last_sell) < min_gap:
            continue
        is_overbought = rsi[i] > 66
        tag = "SELL / OB" if is_overbought else "RESIST"
        m = {
            "time": times[i],
            "position": "aboveBar",
            "color": "#ef4444",
            "shape": "arrowDown",
            "text": tag,
        }
        raw_events.append((i, m, {
            "type": "bearish",
            "tag": "Overbought Peak" if is_overbought else "Swing Resistance",
            "date": date_labels[i],
            "price": round(float(highs[i]), 2),
            "reason": (
                f"Price reversed from swing high with RSI at {rsi[i]:.1f} (overbought zone)."
                if is_overbought
                else "Sellers stepped in near this swing high — supply zone."
            ),
        }))
        used_indices[i] = "sell"
        last_sell = i

    # Priority 3: Recent high-conviction volume breakout or MACD bullish crossover
    start_scan = max(25, n - 45)
    for i in range(start_scan, n):
        if i in used_indices:
            continue
        prev_high = float(np.max(highs[i - 20 : i]))
        vol_ratio = vol[i] / vol_ma[i] if vol_ma[i] > 0 else 1.0
        if closes[i] > prev_high and closes[i] > opens[i] and vol_ratio >= 1.75:
            m = {
                "time": times[i],
                "position": "belowBar",
                "color": "#38bdf8",
                "shape": "circle",
                "text": "BREAKOUT",
            }
            raw_events.append((i, m, {
                "type": "bullish",
                "tag": "Volume Breakout",
                "date": date_labels[i],
                "price": round(float(closes[i]), 2),
                "reason": f"Broke 20-bar high on {vol_ratio:.1f}x average volume — strong buying momentum.",
            }))
            used_indices[i] = "breakout"
        elif macd[i - 1] <= macd_sig[i - 1] and macd[i] > macd_sig[i] and i >= n - 18:
            m = {
                "time": times[i],
                "position": "belowBar",
                "color": "#22c55e",
                "shape": "arrowUp",
                "text": "MACD ↑",
            }
            raw_events.append((i, m, {
                "type": "bullish",
                "tag": "MACD Bullish Cross",
                "date": date_labels[i],
                "price": round(float(closes[i]), 2),
                "reason": "MACD line crossed above signal line — momentum turning positive.",
            }))
            used_indices[i] = "macd"

    raw_events.sort(key=lambda x: x[0])

    # Cap total chart markers to keep the chart super readable (keep most recent 18)
    if len(raw_events) > 18:
        raw_events = raw_events[-18:]

    markers = [e[1] for e in raw_events]
    signals_timeline = [e[2] for e in reversed(raw_events[-10:])]
    return markers, signals_timeline


def _score_stock(
    context_df: pd.DataFrame,
    info: Dict[str, Any],
    supports: List[float],
    resistances: List[float],
) -> Tuple[int, int, int, List[Dict[str, str]]]:
    """Compute transparent Technical (/50) + Fundamental (/50) score with clear reasons."""
    reasons: List[Dict[str, str]] = []
    tech = 0.0
    fund = 0.0

    last = context_df.iloc[-1]
    prev = context_df.iloc[-2] if len(context_df) >= 2 else last
    price = float(last["Close"])
    ema20 = float(last["EMA20"])
    sma50 = float(last["SMA50"])
    sma200 = float(last["SMA200"])
    rsi = float(last["RSI"])
    macd = float(last["MACD"])
    macd_sig = float(last["MACD_Signal"])
    vol = float(last["Volume"])
    vol_ma = float(last["Vol_MA20"]) if float(last["Vol_MA20"]) > 0 else 1.0

    # --- TECHNICAL SCORE (50 pts) ---
    # 1. Trend vs SMA 200 (14 pts)
    if price > sma200:
        tech += 14
        reasons.append({"cat": "tech", "tone": "bull", "title": "Above 200-DMA (Uptrend)", "detail": f"Trading {((price/sma200)-1)*100:.1f}% above its 200-day average — healthy long-term trend."})
    else:
        tech += 3
        reasons.append({"cat": "tech", "tone": "bear", "title": "Below 200-DMA (Downtrend)", "detail": f"Trading {((1-price/sma200))*100:.1f}% below its 200-day average — stay cautious."})

    # 2. SMA 50 vs SMA 200 structure (8 pts)
    if sma50 > sma200 and price > sma50:
        tech += 8
        reasons.append({"cat": "tech", "tone": "bull", "title": "Strong MA Alignment", "detail": "Price > 50-DMA > 200-DMA confirms bullish momentum structure."})
    elif sma50 > sma200:
        tech += 5
        reasons.append({"cat": "tech", "tone": "neutral", "title": "Pullback in Uptrend", "detail": "50-DMA is above 200-DMA, though price dipped under 50-DMA."})
    elif price > ema20:
        tech += 4
        reasons.append({"cat": "tech", "tone": "neutral", "title": "Short-Term Bounce", "detail": "Price reclaimed 20-EMA despite broader moving average weakness."})

    # 3. RSI Zone (12 pts)
    if 32 <= rsi <= 58:
        tech += 12
        reasons.append({"cat": "tech", "tone": "bull", "title": f"Healthy Entry RSI ({rsi:.1f})", "detail": "Ideal buying zone — not overheated, room to move higher."})
    elif rsi < 32:
        tech += 10
        reasons.append({"cat": "tech", "tone": "bull", "title": f"Oversold Zone (RSI {rsi:.1f})", "detail": "Heavily sold off — often sets up bounce opportunities near support."})
    elif 58 < rsi <= 70:
        tech += 7
        reasons.append({"cat": "tech", "tone": "neutral", "title": f"Bullish Momentum (RSI {rsi:.1f})", "detail": "Strong trend, but approaching overbought territory."})
    else:
        tech += 2
        reasons.append({"cat": "tech", "tone": "bear", "title": f"Overbought Alert (RSI {rsi:.1f})", "detail": "Extended rally — waiting for a pullback reduces entry risk."})

    # 4. MACD Momentum (8 pts)
    if macd > macd_sig and macd > 0:
        tech += 8
        reasons.append({"cat": "tech", "tone": "bull", "title": "MACD Bullish & Positive", "detail": "Both MACD and trend momentum are pointing upward."})
    elif macd > macd_sig:
        tech += 6
        reasons.append({"cat": "tech", "tone": "bull", "title": "MACD Turning Bullish", "detail": "MACD crossed above its signal line — early recovery signal."})
    else:
        tech += 2
        reasons.append({"cat": "tech", "tone": "bear", "title": "MACD Bearish", "detail": "Momentum is below signal line — watch for confirmation before entering."})

    # 5. Volume & Position near support (8 pts)
    near_support = supports and ((price - supports[0]) / price) <= 0.045
    vol_ratio = vol / vol_ma
    if near_support:
        tech += 4
        reasons.append({"cat": "tech", "tone": "bull", "title": "Near Key Support Zone", "detail": f"Only {((price-supports[0])/price)*100:.1f}% above strong support — favorable risk/reward."})
    elif resistances and ((resistances[0] - price) / price) <= 0.025:
        tech += 1
        reasons.append({"cat": "tech", "tone": "neutral", "title": "Close to Resistance", "detail": f"Price sits near overhead resistance (₹{resistances[0]:,.2f}) — watch for breakout."})
    else:
        tech += 2.5

    if vol_ratio >= 1.3 and float(last["Close"]) >= float(prev["Close"]):
        tech += 4
        reasons.append({"cat": "tech", "tone": "bull", "title": f"Strong Buying Volume ({vol_ratio:.1f}x)", "detail": "Higher-than-average volume backs today's green move."})
    elif vol_ratio >= 1.3 and float(last["Close"]) < float(prev["Close"]):
        tech += 0.5
        reasons.append({"cat": "tech", "tone": "bear", "title": f"Heavy Selling Volume ({vol_ratio:.1f}x)", "detail": "Above-average volume on a down move signals distribution."})
    else:
        tech += 2.5

    # --- FUNDAMENTAL SCORE (50 pts) ---
    pe = _safe_float(info.get("trailingPE") or info.get("forwardPE"))
    roe = _safe_float(info.get("returnOnEquity"))
    debt_eq = _safe_float(info.get("debtToEquity"))
    rev_growth = _safe_float(info.get("revenueGrowth"))
    profit_margin = _safe_float(info.get("profitMargins"))
    div_yield = _safe_float(info.get("dividendYield"))

    # Note: Yahoo Finance returns debtToEquity as percentage (e.g. 42.5 = 0.425x)
    # 1. Valuation P/E (12 pts)
    if pe is not None and pe > 0:
        if pe <= 22:
            fund += 12
            reasons.append({"cat": "fund", "tone": "bull", "title": f"Attractive Valuation (P/E {pe:.1f})", "detail": "Reasonably priced relative to earnings."})
        elif pe <= 38:
            fund += 8
            reasons.append({"cat": "fund", "tone": "neutral", "title": f"Fair Valuation (P/E {pe:.1f})", "detail": "Standard valuation for quality Indian large-caps."})
        elif pe <= 60:
            fund += 5
            reasons.append({"cat": "fund", "tone": "neutral", "title": f"Rich Valuation (P/E {pe:.1f})", "detail": "Growth expectations are high — sensitive to earnings misses."})
        else:
            fund += 2
            reasons.append({"cat": "fund", "tone": "bear", "title": f"Expensive P/E ({pe:.1f})", "detail": "Trading at a steep earnings multiple."})
    else:
        fund += 5

    # 2. ROE (12 pts)
    if roe is not None:
        roe_pct = roe * 100
        if roe_pct >= 18:
            fund += 12
            reasons.append({"cat": "fund", "tone": "bull", "title": f"High ROE ({roe_pct:.1f}%)", "detail": "Strong capital efficiency and shareholder return."})
        elif roe_pct >= 12:
            fund += 8
            reasons.append({"cat": "fund", "tone": "neutral", "title": f"Solid ROE ({roe_pct:.1f}%)", "detail": "Healthy profitability on equity."})
        elif roe_pct >= 6:
            fund += 5
        else:
            fund += 2
            reasons.append({"cat": "fund", "tone": "bear", "title": f"Weak ROE ({roe_pct:.1f}%)", "detail": "Low return on shareholder capital."})
    else:
        fund += 6

    # 3. Debt-to-Equity (10 pts)
    if debt_eq is not None:
        de_ratio = debt_eq / 100.0 if debt_eq > 5 else debt_eq
        if de_ratio <= 0.4:
            fund += 10
            reasons.append({"cat": "fund", "tone": "bull", "title": f"Low Debt (D/E {de_ratio:.2f})", "detail": "Clean balance sheet with low financial risk."})
        elif de_ratio <= 1.0:
            fund += 7
        elif de_ratio <= 2.0:
            fund += 4
        else:
            fund += 2
            reasons.append({"cat": "fund", "tone": "bear", "title": f"High Debt (D/E {de_ratio:.2f})", "detail": "Elevated leverage increases interest rate & downturn risk."})
    else:
        fund += 6

    # 4. Revenue Growth (10 pts)
    if rev_growth is not None:
        rg_pct = rev_growth * 100
        if rg_pct >= 15:
            fund += 10
            reasons.append({"cat": "fund", "tone": "bull", "title": f"Strong Revenue Growth (+{rg_pct:.1f}%)", "detail": "Top-line sales are expanding briskly YoY."})
        elif rg_pct >= 6:
            fund += 7
        elif rg_pct >= 0:
            fund += 4
        else:
            fund += 1
            reasons.append({"cat": "fund", "tone": "bear", "title": f"Shrinking Revenue ({rg_pct:.1f}%)", "detail": "YoY revenue dipped — check quarterly turnaround."})
    else:
        fund += 5

    # 5. Profit Margin & Dividend bonus (6 pts)
    if profit_margin is not None:
        pm_pct = profit_margin * 100
        if pm_pct >= 15:
            fund += 4
        elif pm_pct >= 8:
            fund += 3
        elif pm_pct > 0:
            fund += 1.5
    else:
        fund += 2.5

    if div_yield is not None and div_yield > 0:
        # Handle Yahoo's occasional percentage vs fraction mismatch
        dy = div_yield * 100 if div_yield < 0.25 else div_yield
        fund += 2 if dy >= 1.2 else 1
    else:
        fund += 0.5

    # Detect whether Yahoo returned real fundamentals or blocked quoteSummary on cloud IP
    has_fundamentals = any(
        _safe_float(info.get(k)) is not None
        for k in ("trailingPE", "forwardPE", "returnOnEquity", "debtToEquity", "revenueGrowth", "profitMargins")
    )

    tech_int = int(round(max(0, min(50, tech))))
    if has_fundamentals:
        fund_int = int(round(max(0, min(50, fund))))
        total = tech_int + fund_int
    else:
        # Cloud host fallback: normalize honestly from technicals so score isn't distorted
        fund_int = 0
        total = int(round(max(0, min(100, tech_int * 2))))
        reasons.append({
            "cat": "fund",
            "tone": "neutral",
            "title": "Fundamentals Limited on Cloud IP",
            "detail": "Yahoo Finance blocks fundamentals from shared cloud servers. Score is scaled from live technical indicators & price action.",
        })

    # Order: bullish first (limit clutter), then neutral, then bearish
    return total, tech_int, fund_int, reasons, has_fundamentals


def analyze_stock(raw_symbol: str, period: str = "1y", exchange: str = "NS", force: bool = False) -> Dict[str, Any]:
    symbol = normalize_symbol(raw_symbol, exchange)
    if period not in VALID_PERIOD_INTERVAL:
        period = "1y"
    p, interval = VALID_PERIOD_INTERVAL[period]
    is_intraday = interval in ("15m", "1h")

    cache_key = f"{symbol}|{p}|{interval}"
    now = time.time()
    if not force:
        with _cache_lock:
            cached = _analysis_cache.get(cache_key)
            if cached and (now - cached[0]) < ANALYSIS_TTL_SEC:
                return cached[1]

    fetched, info = _fetch_history_and_info(symbol, p, interval)
    if fetched is None:
        # Fallback: try switching .NS <-> .BO if user passed a bare Indian stock
        if symbol.endswith(".NS") and "." not in raw_symbol.strip():
            alt = symbol.replace(".NS", ".BO")
            fetched, info = _fetch_history_and_info(alt, p, interval)
            if fetched is not None:
                symbol = alt
        if fetched is None:
            raise ValueError(f"No live market data found for '{symbol}'. Check the NSE/BSE symbol (e.g., RELIANCE, TCS, HDFCBANK).")

    chart_raw, context_raw = fetched
    chart_df = _enrich_indicators(chart_raw)
    context_df = _enrich_indicators(context_raw)

    # Support / Resistance levels from 1y daily context
    ctx_sw_lows, ctx_sw_highs = _detect_swing_points(context_df, window=6)
    low_prices = [float(context_df["Low"].iloc[i]) for i in ctx_sw_lows[-20:]]
    high_prices = [float(context_df["High"].iloc[i]) for i in ctx_sw_highs[-20:]]

    last_bar = context_df.iloc[-1]
    prev_bar = context_df.iloc[-2] if len(context_df) >= 2 else last_bar
    current_price = float(last_bar["Close"])
    prev_close = _safe_float(info.get("previousClose"), float(prev_bar["Close"])) or float(prev_bar["Close"])
    day_change = current_price - prev_close
    day_change_pct = (day_change / prev_close * 100) if prev_close else 0.0

    supports, resistances = _cluster_levels(low_prices + high_prices, current_price, tolerance=0.02)
    # Better separation: cluster lows for support, highs for resistance
    s_only, _ = _cluster_levels(low_prices, current_price, tolerance=0.022)
    _, r_only = _cluster_levels(high_prices, current_price, tolerance=0.022)
    if s_only:
        supports = s_only
    if r_only:
        resistances = r_only

    atr = _safe_float(last_bar["ATR"], current_price * 0.02) or (current_price * 0.02)
    # Fallback levels if stock is at ATH / ATL
    nearest_sup = supports[0] if supports else round(current_price - 1.8 * atr, 2)
    if not supports:
        supports = [round(current_price - 1.8 * atr, 2), round(current_price - 3.2 * atr, 2)]
    if not resistances:
        resistances = [round(current_price + 2.0 * atr, 2), round(current_price + 3.8 * atr, 2)]

    # Actionable Trade Setup / Risk levels
    sl_candidate = min(current_price - 1.5 * atr, nearest_sup * 0.985)
    stop_loss = round(max(current_price * 0.85, sl_candidate), 2)
    risk = max(current_price - stop_loss, current_price * 0.01)
    target_1 = round(max(current_price + 1.5 * risk, resistances[0] if resistances[0] > current_price * 1.02 else current_price + 1.5 * risk), 2)
    target_2 = round(max(current_price + 2.6 * risk, resistances[1] if len(resistances) > 1 and resistances[1] > target_1 * 1.02 else current_price + 2.6 * risk), 2)
    rr_ratio = round((target_1 - current_price) / risk, 2) if risk > 0 else 1.5
    entry_low = round(max(stop_loss * 1.015, min(current_price, max(nearest_sup, current_price * 0.985))), 2)
    entry_high = round(current_price * 1.005, 2)

    markers, signals_timeline = _generate_markers(chart_df, is_intraday)
    total_score, tech_score, fund_score, reasons, has_fundamentals = _score_stock(context_df, info, supports, resistances)
    verdict = _calculate_verdict(total_score)

    # Build lightweight-charts compatible series arrays
    candles = []
    volumes = []
    ema20_line = []
    sma50_line = []
    sma200_line = []
    bb_upper = []
    bb_lower = []
    rsi_line = []
    macd_line = []
    macd_sig_line = []
    macd_hist = []

    seen_times = set()
    for ts, row in chart_df.iterrows():
        t = _format_time_key(ts, is_intraday)
        if t in seen_times:
            continue
        seen_times.add(t)

        o = round(float(row["Open"]), 2)
        h = round(float(row["High"]), 2)
        l = round(float(row["Low"]), 2)
        c = round(float(row["Close"]), 2)
        v = float(row["Volume"]) if not math.isnan(float(row["Volume"])) else 0.0

        candles.append({"time": t, "open": o, "high": h, "low": l, "close": c})
        volumes.append({
            "time": t,
            "value": v,
            "color": "rgba(16, 185, 129, 0.45)" if c >= o else "rgba(239, 68, 68, 0.45)",
        })
        ema20_line.append({"time": t, "value": round(float(row["EMA20"]), 2)})
        sma50_line.append({"time": t, "value": round(float(row["SMA50"]), 2)})
        sma200_line.append({"time": t, "value": round(float(row["SMA200"]), 2)})
        bb_upper.append({"time": t, "value": round(float(row["BB_Upper"]), 2)})
        bb_lower.append({"time": t, "value": round(float(row["BB_Lower"]), 2)})
        rsi_line.append({"time": t, "value": round(float(row["RSI"]), 2)})
        m_val = round(float(row["MACD"]), 3)
        ms_val = round(float(row["MACD_Signal"]), 3)
        mh_val = round(float(row["MACD_Hist"]), 3)
        macd_line.append({"time": t, "value": m_val})
        macd_sig_line.append({"time": t, "value": ms_val})
        macd_hist.append({
            "time": t,
            "value": mh_val,
            "color": "rgba(16, 185, 129, 0.65)" if mh_val >= 0 else "rgba(239, 68, 68, 0.65)",
        })

    # Clean currency & metadata
    currency = info.get("currency") or ("INR" if symbol.endswith((".NS", ".BO")) else "USD")
    exchange_label = "NSE" if symbol.endswith(".NS") else ("BSE" if symbol.endswith(".BO") else info.get("exchange", "US"))
    matched_popular = next((s for s in POPULAR_STOCKS if s["symbol"] == symbol), None)
    company_name = info.get("shortName") or info.get("longName") or (matched_popular["name"] if matched_popular else symbol)

    div_raw = _safe_float(info.get("dividendYield"))
    div_pct = None
    if div_raw is not None:
        div_pct = round(div_raw * 100, 2) if div_raw < 0.25 else round(div_raw, 2)

    de_raw = _safe_float(info.get("debtToEquity"))
    de_ratio = round(de_raw / 100.0, 2) if (de_raw is not None and de_raw > 5) else _round_opt(de_raw, 2)

    result: Dict[str, Any] = {
        "symbol": symbol,
        "displaySymbol": symbol.replace(".NS", "").replace(".BO", ""),
        "name": company_name,
        "exchange": exchange_label,
        "currency": currency,
        "currencySymbol": "₹" if currency == "INR" else "$",
        "sector": info.get("sector") or (matched_popular["sector"] if matched_popular else "—"),
        "industry": info.get("industry") or "—",
        "period": p,
        "interval": interval,
        "isIntraday": is_intraday,
        "updatedAt": time.strftime("%d %b %Y, %I:%M:%S %p"),
        "quote": {
            "price": round(current_price, 2),
            "prevClose": round(prev_close, 2),
            "change": round(day_change, 2),
            "changePct": round(day_change_pct, 2),
            "dayHigh": _round_opt(info.get("dayHigh"), 2) or round(float(last_bar["High"]), 2),
            "dayLow": _round_opt(info.get("dayLow"), 2) or round(float(last_bar["Low"]), 2),
            "week52High": _round_opt(info.get("fiftyTwoWeekHigh"), 2) or round(float(context_df["High"].max()), 2),
            "week52Low": _round_opt(info.get("fiftyTwoWeekLow"), 2) or round(float(context_df["Low"].min()), 2),
            "volume": int(float(last_bar["Volume"])),
            "avgVolume": int(float(last_bar["Vol_MA20"])),
        },
        "score": {
            "total": total_score,
            "technical": tech_score,
            "fundamental": fund_score,
            "fundamentalsAvailable": has_fundamentals,
            "verdict": verdict,
        },
        "tradePlan": {
            "entryLow": entry_low,
            "entryHigh": entry_high,
            "stopLoss": stop_loss,
            "stopLossPct": round(((stop_loss - current_price) / current_price) * 100, 2),
            "target1": target_1,
            "target1Pct": round(((target_1 - current_price) / current_price) * 100, 2),
            "target2": target_2,
            "target2Pct": round(((target_2 - current_price) / current_price) * 100, 2),
            "riskReward": rr_ratio,
            "atr": round(atr, 2),
        },
        "levels": {
            "supports": supports,
            "resistances": resistances,
        },
        "technicals": {
            "rsi": round(float(last_bar["RSI"]), 2),
            "ema20": round(float(last_bar["EMA20"]), 2),
            "sma50": round(float(last_bar["SMA50"]), 2),
            "sma200": round(float(last_bar["SMA200"]), 2),
            "macd": round(float(last_bar["MACD"]), 3),
            "macdSignal": round(float(last_bar["MACD_Signal"]), 3),
            "bbUpper": round(float(last_bar["BB_Upper"]), 2),
            "bbLower": round(float(last_bar["BB_Lower"]), 2),
        },
        "fundamentals": {
            "marketCap": _safe_float(info.get("marketCap")),
            "pe": _round_opt(info.get("trailingPE"), 2),
            "forwardPe": _round_opt(info.get("forwardPE"), 2),
            "pb": _round_opt(info.get("priceToBook"), 2),
            "roePct": _round_opt((_safe_float(info.get("returnOnEquity")) or 0) * 100, 2) if _safe_float(info.get("returnOnEquity")) is not None else None,
            "debtToEquity": de_ratio,
            "revenueGrowthPct": _round_opt((_safe_float(info.get("revenueGrowth")) or 0) * 100, 2) if _safe_float(info.get("revenueGrowth")) is not None else None,
            "profitMarginPct": _round_opt((_safe_float(info.get("profitMargins")) or 0) * 100, 2) if _safe_float(info.get("profitMargins")) is not None else None,
            "dividendYieldPct": div_pct,
            "beta": _round_opt(info.get("beta"), 2),
            "eps": _round_opt(info.get("trailingEps"), 2),
        },
        "reasons": reasons,
        "signalsTimeline": signals_timeline,
        "markers": markers,
        "series": {
            "candles": candles,
            "volumes": volumes,
            "ema20": ema20_line,
            "sma50": sma50_line,
            "sma200": sma200_line,
            "bbUpper": bb_upper,
            "bbLower": bb_lower,
            "rsi": rsi_line,
            "macd": macd_line,
            "macdSignal": macd_sig_line,
            "macdHist": macd_hist,
        },
    }

    with _cache_lock:
        _analysis_cache[cache_key] = (now, result)

    return result


def run_screener(force: bool = False) -> List[Dict[str, Any]]:
    """Fast batch screener using a single yf.download call (avoids 401 crumb spam on cloud hosts)."""
    global _screener_cache
    now = time.time()
    with _cache_lock:
        if not force and _screener_cache[1] and (now - _screener_cache[0]) < SCREENER_TTL_SEC:
            return _screener_cache[1]

    meta_map = {s["symbol"]: s for s in POPULAR_STOCKS}
    rows: List[Dict[str, Any]] = []

    try:
        batch = yf.download(
            SCREENER_SYMBOLS,
            period="1y",
            interval="1d",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=True,
        )
    except Exception:
        batch = None

    if batch is not None and not batch.empty:
        multi = isinstance(batch.columns, pd.MultiIndex)
        for sym in SCREENER_SYMBOLS:
            try:
                if multi:
                    if sym not in batch.columns.get_level_values(0):
                        continue
                    raw_df = batch[sym].dropna(subset=["Open", "High", "Low", "Close"]).copy()
                else:
                    raw_df = batch.dropna(subset=["Open", "High", "Low", "Close"]).copy()

                if len(raw_df) < 30:
                    continue

                df = _enrich_indicators(raw_df)
                last = df.iloc[-1]
                prev = df.iloc[-2] if len(df) >= 2 else last
                price = float(last["Close"])
                prev_close = float(prev["Close"])
                change_pct = ((price - prev_close) / prev_close * 100) if prev_close else 0.0

                sw_l, sw_h = _detect_swing_points(df, window=6)
                low_p = [float(df["Low"].iloc[i]) for i in sw_l[-20:]]
                high_p = [float(df["High"].iloc[i]) for i in sw_h[-20:]]
                supports, _ = _cluster_levels(low_p, price, tolerance=0.022)
                _, resistances = _cluster_levels(high_p, price, tolerance=0.022)

                with _cache_lock:
                    cached_info = _info_cache.get(sym)
                    info = cached_info[1] if (cached_info and (now - cached_info[0]) < INFO_TTL_SEC) else {}

                total, tech_s, fund_s, _, has_f = _score_stock(df, info, supports, resistances)
                verdict = _calculate_verdict(total)
                meta = meta_map.get(sym, {"name": sym, "sector": "NSE"})

                rows.append({
                    "symbol": sym,
                    "displaySymbol": sym.replace(".NS", "").replace(".BO", ""),
                    "name": info.get("shortName") or meta["name"],
                    "sector": info.get("sector") or meta["sector"],
                    "price": round(price, 2),
                    "changePct": round(change_pct, 2),
                    "currencySymbol": "₹",
                    "rsi": round(float(last["RSI"]), 2),
                    "score": total,
                    "techScore": tech_s,
                    "fundScore": fund_s if has_f else None,
                    "verdict": verdict,
                    "signalCount": 0,
                })
            except Exception:
                continue

    rows.sort(key=lambda r: (r["score"], r["changePct"]), reverse=True)
    with _cache_lock:
        if rows:
            _screener_cache = (now, rows)
    return rows


def search_symbols(query: str) -> List[Dict[str, str]]:
    q = query.strip().lower()
    if not q:
        return POPULAR_STOCKS[:12]

    local_hits = [
        s for s in POPULAR_STOCKS
        if q in s["symbol"].lower() or q in s["name"].lower() or q in s["sector"].lower()
    ]
    if len(local_hits) >= 6:
        return local_hits[:10]

    # Live Yahoo Finance autocomplete fallback for any NSE/BSE/US ticker
    hits = list(local_hits)
    existing = {h["symbol"] for h in hits}
    try:
        resp = requests.get(
            "https://query1.finance.yahoo.com/v1/finance/search",
            params={"q": query.strip(), "quotesCount": 8, "newsCount": 0},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=4,
        )
        if resp.status_code == 200:
            for item in resp.json().get("quotes", []):
                sym = item.get("symbol", "")
                if not sym or sym in existing:
                    continue
                if item.get("quoteType") not in ("EQUITY", "ETF", "INDEX"):
                    continue
                exch = item.get("exchange", "")
                # Prefer Indian exchanges first
                label = "NSE" if sym.endswith(".NS") else ("BSE" if sym.endswith(".BO") else exch)
                hits.append({
                    "symbol": sym,
                    "name": item.get("shortname") or item.get("longname") or sym,
                    "sector": label,
                })
                existing.add(sym)
    except Exception:
        pass

    return hits[:10]
