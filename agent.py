import sqlite3
import ollama

def analyze_finances():
    # 1. Connect to local SQLite database
    conn = sqlite3.connect("finance.db")
    cursor = conn.cursor()
    
    # 2. Fetch recent transactions
    cursor.execute("""
        SELECT date, name, amount, category 
        FROM transactions 
        ORDER BY date DESC 
        LIMIT 30
    """)
    rows = cursor.fetchall()
    conn.close()
    
    if not rows:
        print("No transactions found in finance.db. Run plaid_sync.py first.")
        return

    # 3. Format database records into plain text
    formatted_txs = "\n".join([f"{r[0]} | {r[1]} | ${r[2]} | Category: {r[3]}" for r in rows])
    
    prompt = f"""You are a personal financial advisor AI running locally.
Analyze these recent transactions from my database and provide a concise summary of my spending habits, key categories, and any recommendations:

{formatted_txs}
"""

    print("Analyzing transactions locally using Llama 3.1...")

    # 4. Run inference locally via Ollama
    response = ollama.chat(
        model='llama3.1:latest',
        messages=[{'role': 'user', 'content': prompt}]
    )
    
    print("\n================ LOCAL AI INSIGHTS ================")
    print(response['message']['content'])
    print("===================================================")

if __name__ == "__main__":
    analyze_finances()
