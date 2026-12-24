
import os
import requests
import yfinance as yf
import pandas as pd
import numpy as np

SYMBOL = "GC=F"  # Gold futures proxy, NOT broker XAUUSD
TIMEFRAMES = {
    "M5": ("5m", "5d"),
    "M15": ("15m", "30d"),
    "M30": ("30m", "60d"),
    "H1": ("60m", "60d"),
}

def get_data(interval, period):
    df = yf.download(
        SYMBOL,
        interval=interval,
        period=period,
        progress=False,
        auto_adjust=True
    )

    if df.empty:
        raise ValueError(f"No data: {interval}")

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df.dropna()

    if len(df) < 60:
        raise ValueError(f"Not enough candles: {interval}")

    # Exclude the currently forming candle
    return df.iloc[:-1].copy()

def analyze(df):
    df = df.copy()
    close = df["Close"]
    high = df["High"]
    low = df["Low"]

    df["EMA20"] = close.ewm(span=20, adjust=False).mean()
    df["EMA50"] = close.ewm(span=50, adjust=False).mean()

    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/14, min_periods=14, adjust=False
    ).mean()
    avg_loss = loss.ewm(
        alpha=1/14, min_periods=14, adjust=False
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["RSI"] = 100 - (100 / (1 + rs))

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    df["MACD"] = ema12 - ema26
    df["SIGNAL"] = df["MACD"].ewm(
        span=9, adjust=False
    ).mean()

    previous = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - previous).abs(),
        (low - previous).abs()
    ], axis=1).max(axis=1)

    df["ATR"] = tr.ewm(
        alpha=1/14, min_periods=14, adjust=False
    ).mean()

    return df.dropna()

def direction(row):
    if row["EMA20"] > row["EMA50"] and row["MACD"] > row["SIGNAL"]:
        return "BUY"
    if row["EMA20"] < row["EMA50"] and row["MACD"] < row["SIGNAL"]:
        return "SELL"
    return "WAIT"

def send_telegram(message):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        raise ValueError("Missing Telegram secrets")

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    response = requests.post(
        url,
        json={"chat_id": chat_id, "text": message},
        timeout=20
    )
    response.raise_for_status()
    print("Telegram message sent!")

def main():
    print("GOLDSNIPER STARTING")

    try:
        results = {}

        for name, (interval, period) in TIMEFRAMES.items():
            raw = get_data(interval, period)
            data = analyze(raw)
            results[name] = data.iloc[-1]

        # Reject stale candles (conservative age limits)
        now = pd.Timestamp.now(tz="UTC")
        for name, row in results.items():
            candle_time = pd.Timestamp(row.name)
            if candle_time.tzinfo is None:
                candle_time = candle_time.tz_localize("UTC")
            else:
                candle_time = candle_time.tz_convert("UTC")

            max_age = {
                "M5": 15,
                "M15": 35,
                "M30": 65,
                "H1": 125
            }[name]

            age = (now - candle_time).total_seconds() / 60
            if age > max_age or age < 0:
                raise ValueError(f"Stale data: {name}")

        directions = {
            name: direction(row)
            for name, row in results.items()
        }

        buy_count = list(directions.values()).count("BUY")
        sell_count = list(directions.values()).count("SELL")

        h1_direction = directions["H1"]
        m5 = results["M5"]
        price = float(m5["Close"])
        atr = float(m5["ATR"])

        if not np.isfinite(atr) or atr <= 0:
            raise ValueError("Invalid ATR")

        signal = "WAIT"

        # H1 must agree; at least 3 of 4 must agree
        if h1_direction == "BUY" and buy_count >= 3:
            signal = "BUY"
        elif h1_direction == "SELL" and sell_count >= 3:
            signal = "SELL"

        message = (
            "🥷 GOLDSNIPER AI\n"
            "Symbol: GC=F (gold futures proxy)\n\n"
            f"M5: {directions['M5']}\n"
            f"M15: {directions['M15']}\n"
            f"M30: {directions['M30']}\n"
            f"H1: {directions['H1']}\n\n"
        )

        if signal == "BUY":
            sl = price - 1.5 * atr
            tp1 = price + 1.5 * atr
            tp2 = price + 2.25 * atr
            tp3 = price + 3 * atr

            message += (
                "🟢 BUY NOW (experimental)\n"
                f"Entry: {price:.2f}\n"
                f"SL: {sl:.2f}\n"
                f"TP1: {tp1:.2f}\n"
                f"TP2: {tp2:.2f}\n"
                f"TP3: {tp3:.2f}\n"
            )

        elif signal == "SELL":
            sl = price + 1.5 * atr
            tp1 = price - 1.5 * atr
            tp2 = price - 2.25 * atr
            tp3 = price - 3 * atr

            message += (
                "🔴 SELL NOW (experimental)\n"
                f"Entry: {price:.2f}\n"
                f"SL: {sl:.2f}\n"
                f"TP1: {tp1:.2f}\n"
                f"TP2: {tp2:.2f}\n"
                f"TP3: {tp3:.2f}\n"
            )

        else:
            message += (
                "⚪ WAIT - NO TRADE\n"
                "Reason: 3/4 confirmation missing "
                "or H1 disagrees.\n"
            )

        message += (
            "\nRule-based signals. Not guaranteed.\n"
            "Verify broker price, spread and execution."
        )

        print(message)
        send_telegram(message)

    except Exception as error:
        print("SCAN ERROR:", str(error))
        send_telegram(
            "🥷 GOLDSNIPER\n"
            "⚠️ NO SIGNAL\n"
            f"Reason: {str(error)[:200]}"
        )

if __name__ == "__main__":
    main()
