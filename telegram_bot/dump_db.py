import sqlite3
import json

con = sqlite3.connect(r"C:\Users\habts\Downloads\date\telegram_bot\data\sessions.sqlite3")
cur = con.cursor()
row = cur.execute("SELECT payload FROM user_sessions WHERE telegram_id = 8509901536").fetchone()
if row:
    data = json.loads(row[0])
    for k, v in data.items():
        if k != "discovery_profiles" and k != "posts_cache":
            print(f"{k}: {v}")
