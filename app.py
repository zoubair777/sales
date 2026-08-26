from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from pathlib import Path
from datetime import datetime
from threading import Lock
import json

app = Flask(__name__)

# Change this in production
app.secret_key = "change-this-secret-key"

BASE_DIR = Path(__file__).resolve().parent
DB_FILE = BASE_DIR / "db.json"
DB_LOCK = Lock()


# =========================
# DATABASE
# =========================

def save_db(db):
    with DB_LOCK:
        temp_file = DB_FILE.with_suffix(".tmp")

        with open(temp_file, "w", encoding="utf-8") as file:
            json.dump(db, file, ensure_ascii=False, indent=4)

        temp_file.replace(DB_FILE)


def create_default_database():
    db = {
        "users": [
            {
                "id": 1,
                "username": "admin",
                "password": generate_password_hash("admin123"),
                "role": "admin"
            },
            {
                "id": 2,
                "username": "cashier",
                "password": generate_password_hash("cashier123"),
                "role": "cashier"
            }
        ],
        "products": [
            {
                "id": 1,
                "name": "Example Product",
                "price": 10.00,
                "stock": 100
            }
        ],
        "sales": []
    }

    save_db(db)


def load_db():
    if not DB_FILE.exists():
        create_default_database()

    with DB_LOCK:
        with open(DB_FILE, "r", encoding="utf-8") as file:
            return json.load(file)


# =========================
# AUTHORIZATION
# =========================

def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):

        if "user_id" not in session:
            return redirect(url_for("login"))

        return function(*args, **kwargs)

    return wrapper


def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):

        if session.get("role") != "admin":
            flash("Admin access required.", "danger")
            return redirect(url_for("sales"))

        return function(*args, **kwargs)

    return wrapper


# =========================
# GLOBAL USER
# =========================

@app.context_processor
def inject_user():
    return {
        "current_user": session
    }


# =========================
# HOME
# =========================

@app.route("/")
def index():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") == "admin":
        return redirect(url_for("admin"))

    return redirect(url_for("sales"))


# =========================
# LOGIN
# =========================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        db = load_db()

        user = None

        for item in db["users"]:

            if item["username"] == username:
                user = item
                break

        if user and check_password_hash(user["password"], password):

            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]

            if user["role"] == "admin":
                return redirect(url_for("admin"))

            return redirect(url_for("sales"))

        flash("Invalid username or password.", "danger")

    return render_template("login.html")


# =========================
# LOGOUT
# =========================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("login"))


# ============================================================
# ADMIN
# ============================================================

@app.route("/admin")
@login_required
@admin_required
def admin():

    db = load_db()

    total_sales = sum(
        float(sale["total"])
        for sale in db["sales"]
    )

    return render_template(
        "admin.html",
        products=db["products"],
        sales=db["sales"],
        total_sales=total_sales
    )


# =========================
# ADD PRODUCT
# =========================

@app.route("/admin/products/add", methods=["POST"])
@login_required
@admin_required
def add_product():

    name = request.form.get("name", "").strip()

    try:
        price = float(request.form.get("price", "0"))
        stock = int(request.form.get("stock", "0"))

    except ValueError:

        flash(
            "Price and stock must be valid numbers.",
            "danger"
        )

        return redirect(url_for("admin"))

    if not name:

        flash(
            "Product name is required.",
            "danger"
        )

        return redirect(url_for("admin"))

    if price < 0:

        flash(
            "Price cannot be negative.",
            "danger"
        )

        return redirect(url_for("admin"))

    if stock < 0:

        flash(
            "Stock cannot be negative.",
            "danger"
        )

        return redirect(url_for("admin"))

    db = load_db()

    new_id = max(
        [product["id"] for product in db["products"]],
        default=0
    ) + 1

    product = {
        "id": new_id,
        "name": name,
        "price": round(price, 2),
        "stock": stock
    }

    db["products"].append(product)

    save_db(db)

    flash(
        "Product added successfully.",
        "success"
    )

    return redirect(url_for("admin"))


# =========================
# DELETE PRODUCT
# =========================

@app.route(
    "/admin/products/<int:product_id>/delete",
    methods=["POST"]
)
@login_required
@admin_required
def delete_product(product_id):

    db = load_db()

    db["products"] = [
        product
        for product in db["products"]
        if product["id"] != product_id
    ]

    save_db(db)

    flash(
        "Product deleted.",
        "success"
    )

    return redirect(url_for("admin"))


# ============================================================
# SALES / CASHIER
# ============================================================

@app.route("/sales")
@login_required
def sales():

    db = load_db()

    return render_template(
        "sales.html",
        products=db["products"]
    )


# =========================
# CREATE SALE
# =========================

@app.route("/sales/create", methods=["POST"])
@login_required
def create_sale():

    try:

        product_id = int(
            request.form.get("product_id")
        )

        quantity = int(
            request.form.get("quantity", "1")
        )

    except (TypeError, ValueError):

        flash(
            "Invalid product or quantity.",
            "danger"
        )

        return redirect(url_for("sales"))

    if quantity <= 0:

        flash(
            "Quantity must be greater than zero.",
            "danger"
        )

        return redirect(url_for("sales"))

    db = load_db()

    product = None

    for item in db["products"]:

        if item["id"] == product_id:
            product = item
            break

    if product is None:

        flash(
            "Product not found.",
            "danger"
        )

        return redirect(url_for("sales"))

    if quantity > product["stock"]:

        flash(
            f"Only {product['stock']} items available.",
            "danger"
        )

        return redirect(url_for("sales"))

    total = round(
        product["price"] * quantity,
        2
    )

    # Remove quantity from stock
    product["stock"] -= quantity

    sale_id = max(
        [sale["id"] for sale in db["sales"]],
        default=0
    ) + 1

    sale = {
        "id": sale_id,
        "product_id": product["id"],
        "product_name": product["name"],
        "quantity": quantity,
        "unit_price": product["price"],
        "total": total,
        "cashier": session["username"],
        "created_at": datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
    }

    db["sales"].append(sale)

    save_db(db)

    flash(
        f"Sale #{sale_id} completed. Total: {total:.2f}",
        "success"
    )

    return redirect(url_for("sales"))


# =========================
# SALES HISTORY
# =========================

@app.route("/sales/history")
@login_required
def sales_history():

    db = load_db()

    sales = list(reversed(db["sales"]))

    return render_template(
        "history.html",
        sales=sales
    )


# =========================
# START APPLICATION
# =========================

if __name__ == "__main__":

    if not DB_FILE.exists():
        create_default_database()

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )