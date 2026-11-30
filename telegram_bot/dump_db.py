import sqlite3
import json

con = sqlite3.connect(r"C:\Users\habts\Downloads\date\telegram_bot\data\sessions.sqlite3")
cur = con.cursor()
for row in cur.execute("SELECT telegram_id, updated_at FROM user_sessions"):
    print("User ID:", row[0], "Updated:", row[1])
