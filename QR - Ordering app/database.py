import sqlite3

DB_NAME = "restaurant.db"


def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row  # Lets us access columns by name like a dict
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Tables
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tables (
            table_id INTEGER PRIMARY KEY AUTOINCREMENT,
            table_number INTEGER UNIQUE NOT NULL,
            status TEXT DEFAULT 'Available'
        )
    """)

    # 2. Menu Items
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS menu_items (
            item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL,
            is_veg INTEGER DEFAULT 1,
            is_available INTEGER DEFAULT 1
        )
    """)

    # 3. Orders
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            order_id INTEGER PRIMARY KEY AUTOINCREMENT,
            table_id INTEGER NOT NULL,
            status TEXT DEFAULT 'Pending',
            total_amount REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (table_id) REFERENCES tables (table_id)
        )
    """)

    # 4. Order Items (stores price_at_order so past bills stay accurate)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            item_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            price_at_order REAL NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders (order_id),
            FOREIGN KEY (item_id) REFERENCES menu_items (item_id)
        )
    """)

    # Seed 5 tables if empty
    cursor.execute("SELECT COUNT(*) FROM tables")
    if cursor.fetchone()[0] == 0:
        for num in range(1, 6):
            cursor.execute("INSERT INTO tables (table_number) VALUES (?)", (num,))

    # Seed sample menu items if empty
    cursor.execute("SELECT COUNT(*) FROM menu_items")
    if cursor.fetchone()[0] == 0:
        sample_menu = [
            ("Paneer Tikka", "Starters", 220.0, 1, 1),
            ("Crispy Corn", "Starters", 180.0, 1, 1),
            ("Chicken Wings", "Starters", 260.0, 0, 1),
            ("Butter Paneer Masala", "Main Course", 280.0, 1, 1),
            ("Veg Biryani", "Main Course", 240.0, 1, 1),
            ("Chicken Biryani", "Main Course", 300.0, 0, 1),
            ("Butter Naan", "Breads", 50.0, 1, 1),
            ("Cold Coffee", "Beverages", 120.0, 1, 1),
            ("Masala Chai", "Beverages", 40.0, 1, 1),
            ("Gulab Jamun", "Desserts", 90.0, 1, 1),
        ]
        cursor.executemany(
            """
            INSERT INTO menu_items (name, category, price, is_veg, is_available)
            VALUES (?, ?, ?, ?, ?)
            """,
            sample_menu,
        )

    conn.commit()
    conn.close()
    print(f"Database '{DB_NAME}' initialized and seeded successfully.")


if __name__ == "__main__":
    init_db()