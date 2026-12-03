import os
import qrcode
from flask import Flask, jsonify, redirect, render_template, request, url_for
from database import get_db_connection, init_db

app = Flask(__name__)

QR_FOLDER = os.path.join("static", "qrcodes")
os.makedirs(QR_FOLDER, exist_ok=True)


# -------------------- PAGE ROUTES --------------------

@app.route("/")
def home():
    return redirect(url_for("customer_menu", table=1))


@app.route("/menu")
def customer_menu():
    table_number = request.args.get("table", default=1, type=int)
    return render_template("menu.html", table_number=table_number)


@app.route("/kitchen")
def kitchen_view():
    return render_template("kitchen.html")


@app.route("/admin")
def admin_view():
    return render_template("admin.html")


# -------------------- MENU APIs --------------------

@app.route("/api/menu", methods=["GET"])
def get_menu():
    show_all = request.args.get("all", "false").lower() == "true"
    conn = get_db_connection()
    if show_all:
        items = conn.execute("SELECT * FROM menu_items ORDER BY category, name").fetchall()
    else:
        items = conn.execute(
            "SELECT * FROM menu_items WHERE is_available = 1 ORDER BY category, name"
        ).fetchall()
    conn.close()
    return jsonify([dict(item) for item in items])


@app.route("/api/menu", methods=["POST"])
def add_menu_item():
    data = request.get_json()
    name = data.get("name", "").strip()
    category = data.get("category", "").strip()
    price = data.get("price")
    is_veg = 1 if data.get("is_veg", True) else 0

    if not name or not category or price is None:
        return jsonify({"error": "Name, category, and price are required"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO menu_items (name, category, price, is_veg, is_available) VALUES (?, ?, ?, ?, 1)",
        (name, category, float(price), is_veg),
    )
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return jsonify({"message": "Item added", "item_id": new_id}), 201


@app.route("/api/menu/<int:item_id>/toggle", methods=["PATCH"])
def toggle_item_availability(item_id):
    conn = get_db_connection()
    item = conn.execute("SELECT is_available FROM menu_items WHERE item_id = ?", (item_id,)).fetchone()
    if not item:
        conn.close()
        return jsonify({"error": "Item not found"}), 404

    new_status = 0 if item["is_available"] == 1 else 1
    conn.execute("UPDATE menu_items SET is_available = ? WHERE item_id = ?", (new_status, item_id))
    conn.commit()
    conn.close()
    return jsonify({"item_id": item_id, "is_available": new_status})


# -------------------- ORDER APIs --------------------

@app.route("/api/orders", methods=["POST"])
def place_order():
    data = request.get_json()
    table_number = data.get("table_number")
    cart_items = data.get("items", [])

    if not table_number or not cart_items:
        return jsonify({"error": "Table number and at least one item are required"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()

    table = cursor.execute(
        "SELECT table_id FROM tables WHERE table_number = ?", (table_number,)
    ).fetchone()
    if not table:
        cursor.execute("INSERT INTO tables (table_number, status) VALUES (?, 'Occupied')", (table_number,))
        table_id = cursor.lastrowid
    else:
        table_id = table["table_id"]
        cursor.execute("UPDATE tables SET status = 'Occupied' WHERE table_id = ?", (table_id,))

    total_amount = 0.0
    verified_items = []
    for entry in cart_items:
        item = cursor.execute(
            "SELECT item_id, price, is_available FROM menu_items WHERE item_id = ?",
            (entry["item_id"],),
        ).fetchone()
        if not item or item["is_available"] == 0:
            conn.close()
            return jsonify({"error": f"Item ID {entry['item_id']} is unavailable"}), 400
        qty = int(entry.get("quantity", 1))
        if qty <= 0:
            continue
        total_amount += item["price"] * qty
        verified_items.append((item["item_id"], qty, item["price"]))

    if not verified_items:
        conn.close()
        return jsonify({"error": "No valid items in order"}), 400

    cursor.execute(
        "INSERT INTO orders (table_id, status, total_amount) VALUES (?, 'Pending', ?)",
        (table_id, total_amount),
    )
    order_id = cursor.lastrowid

    cursor.executemany(
        "INSERT INTO order_items (order_id, item_id, quantity, price_at_order) VALUES (?, ?, ?, ?)",
        [(order_id, item_id, qty, price) for item_id, qty, price in verified_items],
    )

    conn.commit()
    conn.close()
    return jsonify({"order_id": order_id, "total_amount": total_amount, "status": "Pending"}), 201


@app.route("/api/orders", methods=["GET"])
def get_orders():
    conn = get_db_connection()
    orders = conn.execute("""
        SELECT o.order_id, t.table_number, o.status, o.total_amount, o.created_at
        FROM orders o
        JOIN tables t ON o.table_id = t.table_id
        WHERE o.status != 'Paid'
        ORDER BY o.created_at DESC
    """).fetchall()

    result = []
    for order in orders:
        items = conn.execute("""
            SELECT oi.quantity, oi.price_at_order, m.name
            FROM order_items oi
            JOIN menu_items m ON oi.item_id = m.item_id
            WHERE oi.order_id = ?
        """, (order["order_id"],)).fetchall()

        order_dict = dict(order)
        order_dict["items"] = [dict(i) for i in items]
        result.append(order_dict)

    conn.close()
    return jsonify(result)


@app.route("/api/orders/<int:order_id>", methods=["GET"])
def get_single_order(order_id):
    conn = get_db_connection()
    order = conn.execute("""
        SELECT o.order_id, t.table_number, o.status, o.total_amount, o.created_at
        FROM orders o
        JOIN tables t ON o.table_id = t.table_id
        WHERE o.order_id = ?
    """, (order_id,)).fetchone()
    conn.close()

    if not order:
        return jsonify({"error": "Order not found"}), 404
    return jsonify(dict(order))


@app.route("/api/orders/<int:order_id>/status", methods=["PATCH"])
def update_order_status(order_id):
    data = request.get_json()
    new_status = data.get("status")
    valid_statuses = ["Pending", "Preparing", "Served", "Paid"]

    if new_status not in valid_statuses:
        return jsonify({"error": "Invalid status"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    order = cursor.execute("SELECT table_id FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    if not order:
        conn.close()
        return jsonify({"error": "Order not found"}), 404

    cursor.execute("UPDATE orders SET status = ? WHERE order_id = ?", (new_status, order_id))

    if new_status == "Paid":
        unpaid = cursor.execute(
            "SELECT COUNT(*) FROM orders WHERE table_id = ? AND status != 'Paid'",
            (order["table_id"],),
        ).fetchone()[0]
        if unpaid == 0:
            cursor.execute("UPDATE tables SET status = 'Available' WHERE table_id = ?", (order["table_id"],))

    conn.commit()
    conn.close()
    return jsonify({"order_id": order_id, "status": new_status})


# -------------------- QR & ADMIN STATS APIs --------------------

@app.route("/api/qr/<int:table_number>", methods=["GET"])
def generate_qr(table_number):
    target_url = f"{request.host_url}menu?table={table_number}"
    filename = f"table_{table_number}.png"
    filepath = os.path.join(QR_FOLDER, filename)

    img = qrcode.make(target_url)
    img.save(filepath)

    return jsonify({
        "table_number": table_number,
        "target_url": target_url,
        "qr_image_url": f"/static/qrcodes/{filename}",
    })


@app.route("/api/stats", methods=["GET"])
def get_stats():
    conn = get_db_connection()
    total_orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    total_revenue = conn.execute(
        "SELECT COALESCE(SUM(total_amount), 0) FROM orders WHERE status = 'Paid'"
    ).fetchone()[0]
    active_orders = conn.execute(
        "SELECT COUNT(*) FROM orders WHERE status != 'Paid'"
    ).fetchone()[0]
    conn.close()
    return jsonify({
        "total_orders": total_orders,
        "active_orders": active_orders,
        "total_revenue": total_revenue,
    })


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)