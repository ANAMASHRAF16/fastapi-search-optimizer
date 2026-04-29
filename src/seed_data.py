"""
Seed the products table with 50,000 fake rows.

50K is enough that an unindexed ILIKE search takes ~500ms and an indexed
one takes ~5ms — the gap is visible in a video without staging tricks.
"""

import os
import random

import psycopg2
from dotenv import load_dotenv
from faker import Faker

load_dotenv()

DATABASE_URL = os.environ["DATABASE_URL"]
TARGET_ROWS = int(os.environ.get("SEED_ROWS", "50000"))

CATEGORIES = ["Electronics", "Clothing", "Books", "Home", "Sports", "Toys", "Beauty", "Food"]

fake = Faker()
Faker.seed(42)
random.seed(42)


def main():
    conn = psycopg2.connect(DATABASE_URL)
    conn.autocommit = False
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM products")
    existing = cur.fetchone()[0]
    if existing >= TARGET_ROWS:
        print(f"Already have {existing} products. Skipping seed.")
        return

    print(f"Seeding {TARGET_ROWS - existing} products (existing: {existing})...")

    batch = []
    BATCH_SIZE = 1000
    for i in range(TARGET_ROWS - existing):
        batch.append((
            fake.catch_phrase(),
            fake.text(max_nb_chars=200),
            random.choice(CATEGORIES),
            round(random.uniform(5, 500), 2),
        ))
        if len(batch) >= BATCH_SIZE:
            cur.executemany(
                "INSERT INTO products (name, description, category, price) VALUES (%s, %s, %s, %s)",
                batch,
            )
            conn.commit()
            batch = []
            print(f"  inserted {i + 1} so far...")

    if batch:
        cur.executemany(
            "INSERT INTO products (name, description, category, price) VALUES (%s, %s, %s, %s)",
            batch,
        )
        conn.commit()

    cur.execute("SELECT COUNT(*) FROM products")
    print(f"Done. products table now has {cur.fetchone()[0]} rows.")
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
