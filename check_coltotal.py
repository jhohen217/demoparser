#!/usr/bin/env python3
"""Quick check for col_total values in database"""
import sys
import duckdb

if len(sys.argv) < 2:
    print("Usage: python check_coltotal.py <path_to.duckdb>")
    sys.exit(1)

db_path = sys.argv[1]
conn = duckdb.connect(db_path, read_only=True)

# Check first 5 entries
print("First 5 entries col_total values:")
results = conn.execute("""
    SELECT collection_num, demo_name, col_total 
    FROM kill_collections 
    ORDER BY collection_num 
    LIMIT 5
""").fetchall()

for row in results:
    print(f"  collection_num={row[0]}, demo={row[1][:30]}, col_total={row[2]}")

# Check how many have non-zero col_total
count_nonzero = conn.execute("SELECT COUNT(*) FROM kill_collections WHERE col_total > 0").fetchone()[0]
count_total = conn.execute("SELECT COUNT(*) FROM kill_collections").fetchone()[0]

print(f"\nNon-zero col_total: {count_nonzero}/{count_total}")

# Show some non-zero if they exist
if count_nonzero > 0:
    print("\nSome entries with non-zero col_total:")
    results = conn.execute("""
        SELECT collection_num, demo_name, col_total 
        FROM kill_collections 
        WHERE col_total > 0
        LIMIT 5
    """).fetchall()
    for row in results:
        print(f"  collection_num={row[0]}, demo={row[1][:30]}, col_total={row[2]}")

conn.close()
