import os
import json
import sqlite3
import hashlib
import requests
from pypdf import PdfReader

DB_PATH = os.path.expanduser("~/finance-agent/finance.db")
BALANCES_FILE = os.path.expanduser("~/finance-agent/balances.json")
OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "llama3.1"

def parse_page_with_ollama(page_text: str, page_num: int, filename: str) -> dict:
    prompt = f"""
Extract financial data from page {page_num} of statement "{filename}".
Return ONLY valid JSON with this exact schema:
{{
  "ending_balance": null,
  "transactions": [
    {{"date": "YYYY-MM-DD", "name": "Merchant or description", "amount": 0.00, "category": "Category"}}
  ]
}}

Rules:
- Set "ending_balance" to the statement's New Balance / Ending Balance number if shown on this page, otherwise null.
- Extract ONLY individual dated transactions (purchases, payments, deposits, transfers, fees with a specific date).
- DO NOT include summary box lines like "Previous Balance", "New Balance", "Purchases", "Payment, Credits", "Cash Advances", "Balance Transfers", or "Minimum Payment Due".
- Use the statement's actual year (e.g. 2026) when formatting dates as YYYY-MM-DD.

Page {page_num} text:
{page_text[:8000]}
"""
    resp = requests.post(
        OLLAMA_URL,
        json={
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"num_ctx": 8192, "temperature": 0.0}
        },
        timeout=90
    )
    resp.raise_for_status()
    return json.loads(resp.json()["response"])

def ingest_pdf_report(uploaded_file, target_group: str = None, target_index: int = None, account_label: str = None) -> dict:
    reader = PdfReader(uploaded_file)
    acc_id = account_label if account_label else "PDF Import"
    ending_balance = None
    all_txs = []

    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if not text:
            continue
        parsed = parse_page_with_ollama(text, idx, uploaded_file.name)
        if ending_balance is None and parsed.get("ending_balance") is not None:
            try:
                ending_balance = float(str(parsed["ending_balance"]).replace("$", "").replace(",", ""))
            except (ValueError, TypeError):
                pass
        all_txs.extend(parsed.get("transactions", []))

    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    cursor = conn.cursor()
    inserted = 0

    for tx in all_txs:
        tx_date = str(tx.get("date", "")).strip()
        tx_name = str(tx.get("name", "")).strip()
        if not tx_date or not tx_name:
            continue
        try:
            tx_amt = float(str(tx.get("amount", 0.0)).replace("$", "").replace(",", ""))
        except (ValueError, TypeError):
            continue
        tx_cat = str(tx.get("category", "Uncategorized")).strip()
        tx_id = hashlib.sha256(f"{acc_id}|{tx_date}|{tx_amt}|{tx_name}".encode()).hexdigest()[:24]

        cursor.execute("""
            INSERT OR IGNORE INTO transactions (transaction_id, account_id, amount, date, name, category, merchant_name)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (tx_id, acc_id, tx_amt, tx_date, tx_name, tx_cat, tx_name))
        if cursor.rowcount > 0:
            inserted += 1

    conn.commit()
    conn.close()

    if target_group is not None and target_index is not None and ending_balance is not None and os.path.exists(BALANCES_FILE):
        with open(BALANCES_FILE, "r") as f:
            balances_data = json.load(f)
        balances_data[target_group][target_index]["balance"] = round(ending_balance, 2)
        with open(BALANCES_FILE, "w") as f:
            json.dump(balances_data, f, indent=2)

    return {
        "institution": acc_id,
        "ending_balance": ending_balance if ending_balance is not None else 0.0,
        "transactions_added": inserted
    }
