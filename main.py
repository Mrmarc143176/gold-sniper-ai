
import os
import requests
import yfinance as yf
import pandas as pd
import numpy as np

SYMBOL = "GC=F"  # Gold futures proxy

def get_data(interval, period):
    df = yf.download(
        SYMBOL,
        interval=interval,
        period=period,
        progress=False,
        auto_adjust=True
    )

    if df.empty:
        raise ValueError(f"No market data for {interval}")

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    return df.dropna()

def analyze(df):
    close = df["Close"]
    high = df["High"]
    low = df["Low"]

    df = df.copy()

    df["EMA20"] = close.ewm(span=20).mean()
    df["EMA50"] = close.ewm(span=50).mean()

    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/14, min_periods=14
    ).mean()

    avg_loss = loss.ewm(
        alpha=1/14, min_periods=14
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["RSI"] = 100 - (100 / (1 + rs))

    ema12 = close.ewm(span=12).mean()
    ema26 = close.ewm(span=26).mean()

    df["MACD"] = ema12 - ema26
    df["SIGNAL"] = df["MACD"].ewm(span=9).mean()

    previous_close = close.shift(1)

    tr = pd.concat([
        high - low,
        (high - previous_close).abs(),
        (low - previous_close).abs()
    ], axis=1).max(axis=1)

    df["ATR"] = tr.ewm(
        alpha=1/14, min_periods=14
    ).mean()

    return df.dropna()

def main():
    print("GOLDSNIPER AI STARTING...")

    m5 = analyze(get_data("5m", "5d"))
    m15 = analyze(get_data("15m", "30d"))
    h1 = analyze(get_data("60m", "30d"))

    a = m5.iloc[-1]
    b = m15.iloc[-1]
    c = h1.iloc[-1]

    price = float(a["Close"])
    atr = float(a["ATR"])
    rsi = float(a["RSI"])

    if not np.isfinite(atr) or atr <= 0:
        raise ValueError("Invalid ATR")

    bullish = (
        b["EMA20"] > b["EMA50"]
        and c["EMA20"] > c["EMA50"]
        and a["EMA20"] > a["EMA50"]
        and a["MACD"] > a["SIGNAL"]
        and 50 < rsi < 70
    )

    bearish = (
        b["EMA20"] < b["EMA50"]
        and c["EMA20"] < c["EMA50"]
        and a["EMA20"] < a["EMA50"]
        and a["MACD"] < a["SIGNAL"]
        and 30 < rsi < 50
    )

    signal = "WAIT"
    entry = price
    sl = None
    tp = None

    if bullish:
        signal = "BUY"
        sl = entry - (1.5 * atr)
        tp = entry + (3 * atr)

    elif bearish:
        signal = "SELL"
        sl = entry + (1.5 * atr)
        tp = entry - (3 * atr)

    print("SYMBOL:", SYMBOL)
    print("SIGNAL:", signal)
    print("PRICE:", round(price, 2))
    print("RSI:", round(rsi, 2))

    if signal != "WAIT":
        print("ENTRY:", round(entry, 2))
        print("STOP LOSS:", round(sl, 2))
        print("TAKE PROFIT:", round(tp, 2))

        send_telegram(signal, entry, sl, tp, rsi)

    else:
        print("No confirmed setup. Waiting.")

def send_telegram(signal, entry, sl, tp, rsi):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        print("Telegram not configured yet.")
        return

    message = (
        f"🥇 GOLDSNIPER AI\n\n"
        f"Signal: {signal}\n"
        f"Pair: XAUUSD proxy (GC=F)\n"
        f"Entry: {entry:.2f}\n"
        f"Stop Loss: {sl:.2f}\n"
        f"Take Profit: {tp:.2f}\n"
        f"RSI: {rsi:.2f}\n\n"
        f"Risk/Reward: 1:2\n"
        f"Rule-based signal. Verify price and spread "
        f"with your broker before trading."
    )

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    response = requests.post(
        url,
        json={"chat_id": chat_id, "text": message},
        timeout=20
    )

    response.raise_for_status()
    print("Telegram alert sent!")

if __name__ == "__main__":
    main()
