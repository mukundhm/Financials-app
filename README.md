# Financials-app
This app is to track your financials, and interact with AI using whatsapp. 
# Financials-app

A local-first personal wealth dashboard and WhatsApp AI financial assistant powered by **Streamlit**, **Ollama (`qwen3:8b`)**, **Faster-Whisper**, and **Plaid**.

All financial data, tokens, and LLM inference stay completely local on your machine—nothing is sent to third-party AI cloud services.

---

## Features

- **Unified Wealth Dashboard (`app.py`):** Tracks net worth across bank checking/savings accounts, investments, physical cash (USD & INR with live FX conversion), precious metals, credit cards, and loans, with automatic background sync when local data updates.
- **WhatsApp AI Bridge (`bot.js`):** Connects to a dedicated WhatsApp chat via `whatsapp-web.js` so you can query balances, transactions, and net worth—or update physical cash holdings—using text or voice notes.
- **Local Voice Transcription:** Transcribes WhatsApp voice notes (`ptt`/`audio`) locally on CPU using `faster-whisper` (`small.en`) before passing queries to `qwen3:8b`.
- **Precious Metals Valuation (`metals_widget.py`):** Tracks 24K gold (grams) and silver (kg) holdings against live spot prices.
- **Automated & Local Statement Syncing (`plaid_sync.py`, `local_sync.py`, `pdf_parser.py`):** Syncs bank balances and transactions into SQLite (`finance.db`) and JSON via Plaid API or local PDF/CSV statement parsing.

---

## Repository Structure

```text
Financials-app/
├── app.py               # Streamlit wealth dashboard & embedded AI chat UI
├── agent.py             # Local CLI/helper agent module
├── metals_widget.py     # Gold & silver spot valuation widget
├── pdf_parser.py        # Local Ollama-based PDF statement parser
├── plaid_sync.py        # Plaid API balance & transaction sync script
├── local_sync.py        # Local CSV/statement institution mapper
├── link_setup.py        # Local web flow for linking Plaid accounts
├── run_daily_sync.sh    # Shell wrapper for scheduled daily syncs
├── bot.js               # Node.js WhatsApp bridge (Ollama + Whisper + Physical Cash)
├── package.json         # Node.js dependencies for the WhatsApp bridge
├── package-lock.json    # Locked Node.js dependency tree
└── .gitignore           # Excludes local databases, JSON data, tokens, and sessions
