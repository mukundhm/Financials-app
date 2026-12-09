import os
import json
import streamlit as st

METALS_FILE = os.path.expanduser("~/finance-agent/metals.json")
TROY_OZ_TO_GRAMS = 31.1034768

def load_metals() -> dict:
    default = {
        "silver_kg": 0.0,
        "gold_24k_grams": 0.0,
        "last_gold_oz_usd": 2650.0,
        "last_silver_oz_usd": 31.0,
    }
    if not os.path.exists(METALS_FILE):
        return default
    with open(METALS_FILE, "r") as f:
        data = json.load(f)
    for k, v in default.items():
        data.setdefault(k, v)
    return data

def save_metals(data: dict):
    with open(METALS_FILE, "w") as f:
        json.dump(data, f, indent=2)

@st.cache_data(ttl=900)
def fetch_spot_prices_usd_per_oz() -> tuple[float, float]:
    """Returns (gold_usd_per_oz, silver_usd_per_oz) via yfinance."""
    try:
        import yfinance as yf
        gold_hist = yf.Ticker("GC=F").history(period="1d")
        silver_hist = yf.Ticker("SI=F").history(period="1d")
        gold_oz = float(gold_hist["Close"].iloc[-1]) if not gold_hist.empty else 0.0
        silver_oz = float(silver_hist["Close"].iloc[-1]) if not silver_hist.empty else 0.0
        return gold_oz, silver_oz
    except Exception:
        return 0.0, 0.0

def get_metals_valuation() -> dict:
    data = load_metals()
    live_gold_oz, live_silver_oz = fetch_spot_prices_usd_per_oz()

    gold_oz = live_gold_oz if live_gold_oz > 0 else float(data.get("last_gold_oz_usd", 2650.0))
    silver_oz = live_silver_oz if live_silver_oz > 0 else float(data.get("last_silver_oz_usd", 31.0))

    gold_per_gram = gold_oz / TROY_OZ_TO_GRAMS
    silver_per_kg = (silver_oz / TROY_OZ_TO_GRAMS) * 1000.0

    silver_kg = float(data.get("silver_kg", 0.0))
    gold_g = float(data.get("gold_24k_grams", 0.0))

    gold_val = gold_g * gold_per_gram
    silver_val = silver_kg * silver_per_kg
    total_val = gold_val + silver_val

    # Persist latest spot rates & USD valuations so bot.js stays synced
    if (
        abs(data.get("last_gold_oz_usd", 0) - gold_oz) > 0.01
        or abs(data.get("last_silver_oz_usd", 0) - silver_oz) > 0.01
        or abs(data.get("total_metals_usd", -1) - total_val) > 0.01
    ):
        data["last_gold_oz_usd"] = round(gold_oz, 2)
        data["last_silver_oz_usd"] = round(silver_oz, 2)
        data["silver_value_usd"] = round(silver_val, 2)
        data["gold_value_usd"] = round(gold_val, 2)
        data["total_metals_usd"] = round(total_val, 2)
        save_metals(data)

    return {
        "silver_kg": silver_kg,
        "gold_24k_grams": gold_g,
        "gold_per_gram": gold_per_gram,
        "silver_per_kg": silver_per_kg,
        "gold_value_usd": gold_val,
        "silver_value_usd": silver_val,
        "total_metals_usd": total_val,
        "is_live": (live_gold_oz > 0 and live_silver_oz > 0),
    }
