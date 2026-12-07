import os, time, requests
import pandas as pd
import yfinance as yf
import duckdb
from pathlib import Path

DATA = Path("data"); DATA.mkdir(exist_ok=True)
DB = DATA / "market.duckdb"

TICKERS = ["ENI.MI","ENEL.MI","ISP.MI","UCG.MI","STLA.MI",
           "PRY.MI","RACE.MI","MONC.MI","CPR.MI","BAMI.MI","TEN.MI"]

def fetch(ticker, retries=3):
    for i in range(retries):
        try:
            df = yf.download(ticker, period="3mo", interval="1d",
                             progress=False, auto_adjust=True)
            if df is not None and len(df) > 25:
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                return df
        except Exception as e:
            print(f"{ticker}: {e}")
        time.sleep(2 ** i)
    return None

rows = []
for t in TICKERS:
    df = fetch(t)
    if df is None:
        continue
    vol_ma = df["Volume"].shift(1).rolling(20).mean().iloc[-1]
    last, prev = df.iloc[-1], df.iloc[-2]
    if not vol_ma or vol_ma == 0:
        continue
    rows.append({
        "date": df.index[-1].date().isoformat(),
        "ticker": t,
        "close": float(last["Close"]),
        "ret_pct": float((last["Close"]/prev["Close"] - 1) * 100),
        "rvol": float(last["Volume"] / vol_ma),
        "volume": int(last["Volume"]),
    })
    time.sleep(0.5)

if not rows:
    raise SystemExit("Nessun dato scaricato")

new = pd.DataFrame(rows)

con = duckdb.connect(DB)
con.execute("CREATE TABLE IF NOT EXISTS daily AS SELECT * FROM new WHERE 1=0;")
con.execute("DELETE FROM daily WHERE date IN (SELECT DISTINCT date FROM new);")
con.execute("INSERT INTO daily SELECT * FROM new;")
con.close()

signals = new[(new.rvol >= 2.5) & (new.ret_pct.abs() >= 2.0)]
signals = signals.sort_values("rvol", ascending=False)

if signals.empty:
    msg = "✅ Nessuna anomalia oggi."
else:
    msg = "🚨 Anomalie (RVOL ≥ 2.5, |ret| ≥ 2%)\n\n" + "\n".join(
        f"{r.ticker}: {r.ret_pct:+.2f}% | RVOL {r.rvol:.1f}x | €{r.close:.2f}"
        for r in signals.itertuples()
    )

print(msg)

token = os.getenv("TG_TOKEN")
chat = os.getenv("TG_CHAT_ID")

print(f"DEBUG: Token letto? {bool(token)} | Chat ID letto? {bool(chat)}")

if token and chat:
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": msg},
            timeout=30
        )
        if response.status_code == 200:
            print("✅ Messaggio Telegram inviato con successo!")
        else:
            print(f"❌ Errore Telegram API: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"❌ Errore di connessione: {e}")
else:
    print("⚠️ Secrets non trovate, invio Telegram saltato.")
