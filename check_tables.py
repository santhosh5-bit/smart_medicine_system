"""
check_tables.py
Quick test: lists every table in the database. You can delete this file later.
"""

import database

rows = database.query_all(
    "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
)
names = [r["name"] for r in rows]

print("Tables found:", len(names))
for n in names:
    print(" -", n)