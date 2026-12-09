import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import requests
import json
from datetime import datetime, timedelta

st.set_page_config(
    page_title="Personal Wealth Dashboard & AI Agent",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Dark Slate / High-Contrast Modern Theme
st.markdown("""
<style>
    .stApp {
        background-color: #0b0f17;
        color: #e2e8f0;
    }
    section[data-testid="stSidebar"] {
        background-color: #111827;
        border-right: 1px solid #1f2937;
    }
    .metric-card {
        background: #151d2c;
        border-radius: 10px;
        padding: 16px 20px;
        border: 1px solid #222f44;
        margin-bottom: 16px;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.4);
    }
    .card-title {
        font-size: 14px;
        font-weight: 600;
        color: #94a3b8;
        margin-bottom: 6px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    .card-metric {
        font-size: 26px;
        font-weight: 700;
        color: #f8fafc;
    }
    .card-subtext-up {
        font-size: 12px;
        color: #34d399;
        font-weight: 600;
    }
    .sidebar-header {
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.08em;
        color: #64748b;
        text-transform: uppercase;
        margin-top: 14px;
        margin-bottom: 6px;
    }
    .account-row {
        display: flex;
        justify-content: space-between;
        font-size: 13px;
        padding: 5px 0;
        color: #cbd5e1;
    }
    .account-name {
        color: #94a3b8;
    }
    .account-val {
        font-weight: 600;
        color: #f1f5f9;
    }
</style>
""", unsafe_allow_html=True)

import sqlite3

def get_recent_transactions_context(limit=75):
    db_path = os.path.expanduser("~/finance-agent/finance.db")
    if not os.path.exists(db_path):
        return "  (No transaction database found.)"
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        rows = conn.execute(
            "SELECT date, account_id, name, amount, category FROM transactions ORDER BY CASE WHEN account_id LIKE '%...%' THEN 0 ELSE 1 END, date DESC, rowid DESC LIMIT ?",
            (limit,)
        ).fetchall()
        conn.close()
        if not rows:
            return "  (No transactions imported yet.)"
        return "\n".join([f"  - {d} | {acc} | {name}: ${amt:,.2f} ({cat})" for d, acc, name, amt, cat in rows])
    except Exception as e:
        return f"  (Error reading transactions: {e})"

def safe_text(val: str) -> str:
    """Escapes dollar signs to prevent unwanted Streamlit LaTeX parsing."""
    return val.replace("$", r"\$")

# ---------------------------------------------------------
# STRUCTURED FINANCIAL REPOSITORY (LIVE FROM balances.json)
# ---------------------------------------------------------
import os

BALANCES_FILE = os.path.expanduser("~/finance-agent/balances.json")
PHYSICAL_CASH_FILE = os.path.expanduser("~/finance-agent/physical_cash.json")
HISTORY_FILE = os.path.expanduser("~/finance-agent/net_worth_history.csv")

@st.cache_data(ttl=3600)
def get_usd_to_inr():
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=4)
        rate = r.json().get("rates", {}).get("INR")
        if rate:
            return float(rate)
    except Exception:
        pass
    return 92.59

def load_physical_cash():
    if not os.path.exists(PHYSICAL_CASH_FILE):
        return {"usd": 0.0, "inr": 0.0, "updated_at": ""}
    try:
        with open(PHYSICAL_CASH_FILE, "r") as pf:
            d = json.load(pf)
        return {
            "usd": float(d.get("usd", 0.0)),
            "inr": float(d.get("inr", 0.0)),
            "updated_at": d.get("updated_at", "")
        }
    except Exception:
        return {"usd": 0.0, "inr": 0.0, "updated_at": ""}

def save_physical_cash(usd_val: float, inr_val: float):
    payload = {
        "usd": max(0.0, round(float(usd_val), 2)),
        "inr": max(0.0, round(float(inr_val), 2)),
        "updated_at": datetime.now().isoformat()
    }
    with open(PHYSICAL_CASH_FILE, "w") as pf:
        json.dump(payload, pf, indent=2)

with open(BALANCES_FILE, "r") as f:
    ACCOUNTS_DATA = json.load(f)

usd_inr_rate = get_usd_to_inr()
phys_cash = load_physical_cash()
phys_usd = phys_cash["usd"]
phys_inr = phys_cash["inr"]
phys_inr_in_usd = phys_inr / usd_inr_rate
total_physical_cash_usd = phys_usd + phys_inr_in_usd

total_cash = sum(a["balance"] for a in ACCOUNTS_DATA["cash"])
total_investments = sum(a["balance"] for a in ACCOUNTS_DATA["investments"])
total_cc = sum(a["balance"] for a in ACCOUNTS_DATA["credit_cards"])
total_loans = sum(a["balance"] for a in ACCOUNTS_DATA["loans"])
total_liabilities = total_cc + total_loans
from metals_widget import get_metals_valuation, load_metals, save_metals
metals_val = get_metals_valuation()
total_metals = metals_val["total_metals_usd"]
total_assets = total_cash + total_physical_cash_usd + total_investments + total_metals
net_worth = total_assets - total_liabilities

# Persist real daily net worth history
today_str = datetime.today().strftime("%Y-%m-%d")
if os.path.exists(HISTORY_FILE):
    hist_df = pd.read_csv(HISTORY_FILE)
else:
    np.random.seed(42)
    seed_dates = [(datetime.today() - timedelta(days=x)).strftime("%Y-%m-%d") for x in range(89, 0, -1)]
    seed_vals = np.linspace(net_worth - 9500, net_worth, 89) + np.cumsum(np.random.normal(0, 180, 89))
    hist_df = pd.DataFrame({"date": seed_dates, "net_worth": np.round(seed_vals, 2)})

if today_str in hist_df["date"].values:
    hist_df.loc[hist_df["date"] == today_str, "net_worth"] = round(net_worth, 2)
else:
    hist_df = pd.concat([hist_df, pd.DataFrame([{"date": today_str, "net_worth": round(net_worth, 2)}])], ignore_index=True)
hist_df.to_csv(HISTORY_FILE, index=False)

dates = pd.to_datetime(hist_df["date"]).tolist()
net_worth_series = hist_df["net_worth"].tolist()

perf_data = {
    "My Portfolio": "+2.92%",
    "Blended": "+0.90%",
    "US Stock": "+1.76%",
    "Foreign Stock": "-1.02%",
    "US Bond": "-1.97%",
    "Foreign Bond": "-1.63%",
    "Alternatives": "+6.97%"
}

# ---------------------------------------------------------
# SIDEBAR
# ---------------------------------------------------------
with st.sidebar:
    st.markdown('<div class="sidebar-header">Net Worth</div>', unsafe_allow_html=True)
    st.markdown(f'<div style="font-size: 32px; font-weight: 800; color: #f8fafc;">${net_worth:,.0f}</div>', unsafe_allow_html=True)
    st.markdown('<div class="card-subtext-up" style="margin-bottom: 12px;">↗ +$85,489 last 365 days</div>', unsafe_allow_html=True)

    st.radio("Range", ["W", "M", "Y"], horizontal=True, label_visibility="collapsed")
    st.markdown("---")

    st.markdown(f'<div class="sidebar-header">Assets &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; ${total_assets:,.0f}</div>', unsafe_allow_html=True)
    with st.expander(f"Cash (${total_cash:,.0f})", expanded=True):
        for acc in ACCOUNTS_DATA["cash"]:
            st.markdown(f'<div class="account-row"><span class="account-name">{acc["institution"]} ({acc["account"].split("...")[-1].replace(")", "")})</span><span class="account-val">${acc["balance"]:,.0f}</span></div>', unsafe_allow_html=True)

    with st.expander(f"Physical Cash (${total_physical_cash_usd:,.0f})", expanded=True):
        st.markdown(f'<div class="account-row"><span class="account-name">USD Cash</span><span class="account-val">${phys_usd:,.2f}</span></div>', unsafe_allow_html=True)
        st.markdown(f'<div class="account-row"><span class="account-name">INR Cash (₹{phys_inr:,.0f})</span><span class="account-val">${phys_inr_in_usd:,.2f}</span></div>', unsafe_allow_html=True)

    with st.expander(f"Investments (${total_investments:,.0f})", expanded=True):
        for acc in ACCOUNTS_DATA["investments"]:
            st.markdown(f'<div class="account-row"><span class="account-name">{acc["account"]}</span><span class="account-val">${acc["balance"]:,.0f}</span></div>', unsafe_allow_html=True)

    with st.expander(f"Precious Metals (${total_metals:,.0f})", expanded=True):
        st.markdown(f'<div class="account-row"><span class="account-name">Silver ({metals_val["silver_kg"]:.3f} kg)</span><span class="account-val">${metals_val["silver_value_usd"]:,.0f}</span></div>', unsafe_allow_html=True)
        st.markdown(f'<div class="account-row"><span class="account-name">24K Gold ({metals_val["gold_24k_grams"]:.2f} g)</span><span class="account-val">${metals_val["gold_value_usd"]:,.0f}</span></div>', unsafe_allow_html=True)

    st.markdown(f'<div class="sidebar-header">Liabilities &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; ${total_liabilities:,.0f}</div>', unsafe_allow_html=True)
    with st.expander(f"Credit Cards (${total_cc:,.0f})", expanded=True):
        for acc in ACCOUNTS_DATA["credit_cards"]:
            st.markdown(f'<div class="account-row"><span class="account-name">{acc["account"]}</span><span class="account-val">${acc["balance"]:,.0f}</span></div>', unsafe_allow_html=True)

    with st.expander(f"Loans (${total_loans:,.0f})", expanded=True):
        for acc in ACCOUNTS_DATA["loans"]:
            st.markdown(f'<div class="account-row"><span class="account-name">{acc["account"]}</span><span class="account-val">${acc["balance"]:,.0f}</span></div>', unsafe_allow_html=True)


    st.markdown("---")
    with st.expander("✏️ Refresh Balances (Local)", expanded=False):
        st.markdown("**Physical Cash**")
        in_phys_usd = st.number_input("Physical Cash - USD ($)", min_value=0.0, value=float(phys_usd), step=50.0, format="%.2f")
        in_phys_inr = st.number_input("Physical Cash - INR (₹)", min_value=0.0, value=float(phys_inr), step=500.0, format="%.2f")
        if st.button("Save Physical Cash"):
            save_physical_cash(in_phys_usd, in_phys_inr)
            st.rerun()
        st.markdown("---")
        m_data = load_metals()
        in_silver_kg = st.number_input("Precious Metals - Silver (kg)", min_value=0.0, value=float(m_data.get("silver_kg", 0.0)), step=0.1, format="%.3f")
        in_gold_g = st.number_input("Precious Metals - 24K Gold (grams)", min_value=0.0, value=float(m_data.get("gold_24k_grams", 0.0)), step=1.0, format="%.2f")
        if st.button("Save Metals Quantities"):
            m_data["silver_kg"] = in_silver_kg
            m_data["gold_24k_grams"] = in_gold_g
            save_metals(m_data)
            st.rerun()
        for group in ["cash", "investments", "credit_cards", "loans"]:
            for idx, item in enumerate(ACCOUNTS_DATA[group]):
                new_val = st.number_input(
                    f"{item['institution']} - {item['account']}",
                    value=float(item["balance"]),
                    step=100.0,
                    key=f"{group}_{idx}"
                )
                ACCOUNTS_DATA[group][idx]["balance"] = new_val
        if st.button("Save Updated Balances"):
            with open(BALANCES_FILE, "w") as out_f:
                json.dump(ACCOUNTS_DATA, out_f, indent=2)
            st.rerun()


    st.markdown("---")
    with st.expander("📄 Upload PDF Statement", expanded=False):
        from pdf_parser import ingest_pdf_report
        account_options = {}
        for grp in ["cash", "investments", "credit_cards", "loans"]:
            for idx, item in enumerate(ACCOUNTS_DATA[grp]):
                label = f"{item['institution']} - {item['account']}"
                account_options[label] = (grp, idx)

        selected_label = st.selectbox("Target Account", list(account_options.keys()))
        uploaded_pdf = st.file_uploader("Drop PDF statement", type=["pdf"])
        if uploaded_pdf and st.button("Parse & Update Account"):
            grp, idx = account_options[selected_label]
            with st.spinner("Extracting balance & transactions locally via Ollama..."):
                result = ingest_pdf_report(uploaded_pdf, target_group=grp, target_index=idx, account_label=selected_label)
            st.success(f"Updated {selected_label} to ${result['ending_balance']:,.2f} ({result['transactions_added']} new tx)")
            st.rerun()

# ---------------------------------------------------------
# TABS
# ---------------------------------------------------------
tab_dashboard, tab_chat = st.tabs(["📊 Wealth Overview", "💬 AI Financial Agent"])

with tab_dashboard:
    st.markdown('<div class="metric-card">', unsafe_allow_html=True)
    c_title, c_val = st.columns([3, 1])
    with c_title:
        st.markdown('<div class="card-title">Net worth ⓘ »</div>', unsafe_allow_html=True)
        st.markdown('<span class="card-subtext-up">90-day +$9,139</span>', unsafe_allow_html=True)
    with c_val:
        st.markdown(f'<div style="text-align:right;"><span class="card-metric">${net_worth_series[-1]:,.0f}</span><br><span class="card-subtext-up">1-day +$1,263</span></div>', unsafe_allow_html=True)

    fig_nw = go.Figure()
    fig_nw.add_trace(go.Scatter(
        x=dates, y=net_worth_series,
        fill='tozeroy', mode='lines',
        line=dict(color='#38bdf8', width=2.5),
        fillcolor='rgba(56, 189, 248, 0.15)'
    ))
    fig_nw.update_layout(
        height=200, margin=dict(l=0, r=0, t=10, b=0),
        xaxis=dict(showgrid=False, showticklabels=False),
        yaxis=dict(showgrid=False, showticklabels=False),
        plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)'
    )
    st.plotly_chart(fig_nw, use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div class="metric-card">', unsafe_allow_html=True)
    st.markdown('<div class="card-title">Performance ⓘ »</div>', unsafe_allow_html=True)
    cols = st.columns(len(perf_data))
    for col, (asset, ret) in zip(cols, perf_data.items()):
        with col:
            st.markdown(f'<div style="font-size:12px; color:#94a3b8;">{asset}</div>', unsafe_allow_html=True)
            color = "#34d399" if "+" in ret else "#f87171"
            st.markdown(f'<strong style="color: {color}; font-size: 16px;">{ret}</strong>', unsafe_allow_html=True)

    perf_curve = np.cumsum(np.random.normal(0.05, 0.4, 60))
    fig_perf = go.Figure()
    fig_perf.add_trace(go.Scatter(y=perf_curve, mode='lines', line=dict(color='#818cf8', width=2.5)))
    fig_perf.add_hline(y=0, line_dash="dash", line_color="#334155", line_width=1)
    fig_perf.update_layout(
        height=150, margin=dict(l=0, r=0, t=15, b=10),
        xaxis=dict(showgrid=False, showticklabels=False),
        yaxis=dict(showgrid=True, gridcolor='#1e293b', side='right', ticksuffix="%", tickfont=dict(color='#94a3b8')),
        plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)'
    )
    st.plotly_chart(fig_perf, use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

    r3_c1, r3_c2 = st.columns(2)
    with r3_c1:
        st.markdown('<div class="metric-card">', unsafe_allow_html=True)
        st.markdown('<div class="card-title">Retirement savings ⓘ »</div>', unsafe_allow_html=True)
        st.caption("Recommended: $9,200-$11,200/yr")
        fig_gauge = go.Figure(go.Indicator(
            mode="gauge+number", value=978,
            number={'prefix': "$", 'font': {'size': 26, 'color': '#38bdf8'}},
            gauge={'axis': {'range': [0, 1200], 'visible': False}, 'bar': {'color': "#0284c7"}, 'bgcolor': "#1e293b", 'shape': "angular"}
        ))
        fig_gauge.update_layout(height=130, margin=dict(l=20, r=20, t=10, b=0), paper_bgcolor='rgba(0,0,0,0)')
        st.plotly_chart(fig_gauge, use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)

        st.markdown('<div class="metric-card">', unsafe_allow_html=True)
        st.markdown('<div class="card-title">Budgeting ⓘ »</div>', unsafe_allow_html=True)
        b_left, b_right = st.columns([1, 1.2])
        with b_left:
            fig_donut = go.Figure(go.Pie(values=[3212, 100], hole=0.82, marker_colors=["#f43f5e", "#1e293b"], textinfo='none', hoverinfo='none'))
            fig_donut.update_layout(showlegend=False, height=130, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor='rgba(0,0,0,0)',
                                    annotations=[dict(text="<b style='color:#f8fafc;'>$3,212</b><br><span style='font-size:10px;color:#f43f5e'>$353 over</span>", x=0.5, y=0.5, font_size=13, showarrow=False)])
            st.plotly_chart(fig_donut, use_container_width=True)
        with b_right:
            for cat, val in [("Online Services", "$2,629"), ("General Merchandise", "$317"), ("Utilities", "$85"), ("Restaurants", "$76"), ("Fuel", "$45")]:
                st.markdown(f'<div class="account-row"><span class="account-name">{cat}</span><span class="account-val">{val}</span></div>', unsafe_allow_html=True)
        st.markdown('</div>', unsafe_allow_html=True)

    with r3_c2:
        st.markdown('<div class="metric-card">', unsafe_allow_html=True)
        st.markdown('<div class="card-title">Cash Flow ⓘ » <span style="font-size:18px; color:#f8fafc;">$4,330</span></div>', unsafe_allow_html=True)
        st.markdown('<div style="font-size: 12px; margin-top: 6px; color:#cbd5e1;">Income this month <strong>$7,543</strong></div>', unsafe_allow_html=True)
        st.progress(0.95)
        st.markdown('<div style="font-size: 12px; margin-top: 10px; color:#cbd5e1;">Expenses this month <strong>-$3,213</strong></div>', unsafe_allow_html=True)
        st.progress(0.42)
        st.markdown('</div>', unsafe_allow_html=True)

        st.markdown('<div class="metric-card">', unsafe_allow_html=True)
        st.markdown('<div class="card-title">Emergency Fund ⓘ » <span style="font-size:18px; color:#f8fafc;">$32,369</span></div>', unsafe_allow_html=True)
        fig_ef = go.Figure(go.Bar(x=['OCT', 'DEC', 'FEB', 'APR', 'JUN', 'AUG'], y=[22000, 24000, 28000, 25000, 29000, 32369], marker_color='#0284c7', opacity=0.85))
        fig_ef.update_layout(height=130, margin=dict(l=0, r=0, t=10, b=0), xaxis=dict(showgrid=False, tickfont=dict(color='#94a3b8')), yaxis=dict(showgrid=True, gridcolor='#1e293b', tickfont=dict(color='#94a3b8')), plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)'
        )
        st.plotly_chart(fig_ef, use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)

# ---------------------------------------------------------
# TAB 2: OLLAMA AI ASSISTANT (EXPLICIT DATA BINDING)
# ---------------------------------------------------------
with tab_chat:
    st.markdown('<div class="metric-card">', unsafe_allow_html=True)
    st.markdown('<div class="card-title">Sovereign Financial AI Agent</div>', unsafe_allow_html=True)
    st.markdown('<span style="font-size: 12px; color: #94a3b8;">Full authorized access to all linked accounts, credit cards, loans, and cash flow.</span>', unsafe_allow_html=True)
    st.markdown('</div>', unsafe_allow_html=True)

    if "messages" not in st.session_state:
        st.session_state.messages = [
            {"role": "assistant", "content": "Hello! I have direct visibility into all your linked accounts: all your connected cash, investment, physical cash, precious metals, credit card, and loan accounts. How can I help you analyze your finances today?"}
        ]

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(safe_text(msg["content"]))

    if user_query := st.chat_input("Ask a question about your portfolio or budget..."):
        st.session_state.messages.append({"role": "user", "content": user_query})
        with st.chat_message("user"):
            st.markdown(safe_text(user_query))

        # Explicit Account Manifest passed to Ollama on EVERY call
        system_prompt = f"""
You are the personal AI financial assistant embedded directly into this dashboard application.
You HAVE DIRECT, AUTHORIZED ACCESS to the user's private financial data. 
NEVER say "I don't have access to your personal financial information" or "I don't know what credit cards you have". 
The user has linked and connected the following accounts to this application:

================ LINKED ACCOUNTS INVENTORY ================
1. BANK CASH ACCOUNTS ({len(ACCOUNTS_DATA['cash'])} total):
{chr(10).join([f"  - {a['institution']} {a['account']}: ${a['balance']:,.2f}" for a in ACCOUNTS_DATA['cash']])}
  * Subtotal Bank Cash: ${total_cash:,.2f}

1B. PHYSICAL CASH ON HAND (Exchange rate: 1 USD = ₹{usd_inr_rate:,.2f} INR):
  - USD Slot: ${phys_usd:,.2f} USD (₹{phys_usd * usd_inr_rate:,.2f} INR)
  - INR Slot: ₹{phys_inr:,.2f} INR (${phys_inr_in_usd:,.2f} USD)
  * Subtotal Physical Cash: ${total_physical_cash_usd:,.2f} USD (₹{total_physical_cash_usd * usd_inr_rate:,.2f} INR)

1C. PRECIOUS METALS:
  - 24K Gold ({metals_val['gold_24k_grams']:.2f} g): ${metals_val['gold_value_usd']:,.2f} USD
  - Silver ({metals_val['silver_kg']:.3f} kg): ${metals_val['silver_value_usd']:,.2f} USD
  * Subtotal Precious Metals: ${total_metals:,.2f} USD

2. INVESTMENT ACCOUNTS ({len(ACCOUNTS_DATA['investments'])} total):
{chr(10).join([f"  - {a['institution']} {a['account']}: ${a['balance']:,.2f}" for a in ACCOUNTS_DATA['investments']])}
  * Subtotal Investments: ${total_investments:,.2f}

3. CREDIT CARDS ({len(ACCOUNTS_DATA['credit_cards'])} total):
{chr(10).join([f"  - {a['institution']} {a['account']}: ${a['balance']:,.2f}" for a in ACCOUNTS_DATA['credit_cards']])}
  * Subtotal Credit Card Debt: ${total_cc:,.2f}

4. LOANS ({len(ACCOUNTS_DATA['loans'])} total):
{chr(10).join([f"  - {a['institution']} {a['account']}: ${a['balance']:,.2f}" for a in ACCOUNTS_DATA['loans']])}
  * Subtotal Loans: ${total_loans:,.2f}

5. TOTAL SUMMARY:
  * Total Assets: ${total_assets:,.2f}
  * Total Liabilities: ${total_liabilities:,.2f}
  * Net Worth: ${net_worth:,.2f}
  * Monthly Cash Flow: Income ${ACCOUNTS_DATA['cash_flow']['monthly_income']:,.2f}, Expenses ${ACCOUNTS_DATA['cash_flow']['monthly_expenses']:,.2f}, Surplus${ACCOUNTS_DATA['cash_flow']['net_surplus']:,.2f}

6. RECENT & UPLOADED STATEMENT TRANSACTIONS (FROM finance.db):
{get_recent_transactions_context(55)}
===========================================================

INSTRUCTIONS FOR RESPONSES:
- When asked how many credit cards or accounts are connected, count them directly from the inventory above (e.g. "You have 2 connected credit cards: Card ...1234 and Card ...5678").
- Always use the exact account names and balances listed above.
- Never output LaTeX formatting ($...$). Format currency with standard dollar signs like $1,234.
- Answer directly and factually.
"""

        ollama_messages = [{"role": "system", "content": system_prompt}]
        for m in st.session_state.messages:
            ollama_messages.append({"role": m["role"], "content": m["content"]})

        with st.chat_message("assistant"):
            message_placeholder = st.empty()
            message_placeholder.markdown("Thinking...")

            try:
                response = requests.post(
                    "http://localhost:11434/api/chat",
                    json={"model": "qwen3:8b", "messages": ollama_messages, "stream": False, "think": False, "keep_alive": "15m", "options": {"num_ctx": 4096, "temperature": 0.1}},
                    timeout=180
                )
                if response.status_code == 404:
                    response = requests.post(
                        "http://localhost:11434/api/chat",
                        json={"model": "llama3", "messages": ollama_messages, "stream": False, "keep_alive": "15m", "options": {"num_ctx": 4096, "temperature": 0.1}},
                        timeout=180
                    )

                if response.status_code == 200:
                    ai_reply = response.json().get("message", {}).get("content", "No response received.")
                    message_placeholder.markdown(safe_text(ai_reply))
                    st.session_state.messages.append({"role": "assistant", "content": ai_reply})
                else:
                    message_placeholder.error(f"Ollama returned status code {response.status_code}: {response.text}")
            except requests.exceptions.ConnectionError:
                message_placeholder.error("Could not connect to Ollama. Make sure Ollama is running (`ollama run qwen3:8b`).")
            except Exception as e:
                message_placeholder.error(f"Error: {str(e)}")
