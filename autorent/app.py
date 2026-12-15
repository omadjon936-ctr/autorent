"""
AutoRent — Avtomobillar ijarasi axborot tizimi (7-variant).
Muallif: Shoturayev Azizbek
Texnologiyalar: Python 3, Flask, SQLite, Docker, GitHub Actions CI/CD, REST API Mikroservis.
"""
import os
import random
from datetime import datetime, date, timedelta
from functools import wraps

# .env faylini qo'shimcha kutubxonasiz xavfsiz yuklash
if os.path.exists(".env"):
    with open(".env", encoding="utf-8") as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, jsonify
)
from werkzeug.security import generate_password_hash

from database import get_db, close_db, init_db, verify_user, get_user_by_id
from pricing_client import (
    calculate_rental_price,
    calculate_price_local,
    check_pricing_service_health,
    get_pricing_service_url,
)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "autorent-dev-secret-key-2026")
app.teardown_appcontext(close_db)

# Ilova ishga tushganda bazani tayyorlash
init_db()


# ----------------- Yordamchi funksiyalar va dekoratorlar -----------------

def format_som(value):
    try:
        return f"{int(value):,}".replace(",", " ") + " so'm"
    except (TypeError, ValueError):
        return "0 so'm"


app.jinja_env.filters["som"] = format_som


def get_current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return get_user_by_id(uid)


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            flash("Davom etish uchun tizimga kiring.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            return redirect(url_for("login"))
        if user["role"] != "admin":
            flash("Ushbu bo'limga faqat administrator kira oladi.", "danger")
            return redirect(url_for("client_dashboard"))
        return fn(*args, **kwargs)
    return wrapper


# ----------------- Sog'liq tekshiruvi (CI/CD va Render uchun) -----------------

@app.route("/health")
def health():
    db = get_db()
    car_count = db.execute("SELECT COUNT(*) FROM cars").fetchone()[0]
    return jsonify({
        "status": "ok",
        "service": "autorent-monolith",
        "cars_in_db": car_count,
        "pricing_service_url": get_pricing_service_url() or "local_fallback",
    }), 200


# ----------------- Yagona avtorizatsiya (rolni avtomatik aniqlash) -----------------

@app.route("/")
def index():
    user = get_current_user()
    if user:
        return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "client_dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    user = get_current_user()
    if user:
        return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "client_dashboard"))

    if request.method == "POST":
        login_input = request.form.get("login", "").strip()
        password = request.form.get("password", "")

        if not login_input or not password:
            flash("Email (yoki telefon) va parolni kiriting.", "danger")
            return render_template("login.html")

        found = verify_user(login_input, password)
        if not found:
            flash("Login yoki parol noto'g'ri. Qaytadan urinib ko'ring.", "danger")
            return render_template("login.html")

        session["user_id"] = found["id"]
        session["role"] = found["role"]
        flash(f"Xush kelibsiz, {found['full_name']}!", "success")
        if found["role"] == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("client_dashboard"))

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if get_current_user():
        return redirect(url_for("index"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        driver_license = request.form.get("driver_license", "").strip().upper()
        password = request.form.get("password", "")

        if not full_name or not email or not phone or not password:
            flash("Barcha majburiy maydonlarni to'ldiring.", "danger")
            return render_template("register.html")

        if len(password) < 6:
            flash("Parol kamida 6 ta belgidan iborat bo'lishi kerak.", "danger")
            return render_template("register.html")

        db = get_db()
        exists = db.execute("SELECT id FROM users WHERE lower(email) = ?", (email,)).fetchone()
        if exists:
            flash("Bu email bilan hisob allaqachon ro'yxatdan o'tgan.", "danger")
            return render_template("register.html")

        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        cur = db.execute(
            """INSERT INTO users (full_name, email, phone, driver_license, password_hash, role, created_at)
               VALUES (?, ?, ?, ?, ?, 'client', ?)""",
            (full_name, email, phone, driver_license, generate_password_hash(password), now),
        )
        db.commit()

        session["user_id"] = cur.lastrowid
        session["role"] = "client"
        flash("Mijoz kabineti muvaffaqiyatli yaratildi!", "success")
        return redirect(url_for("client_dashboard"))

    return render_template("register.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Tizimdan muvaffaqiyatli chiqdingiz.", "info")
    return redirect(url_for("login"))


# ----------------- Mijoz kabineti (Katalog, Bron, To'lov) -----------------

@app.route("/client")
@login_required
def client_dashboard():
    user = get_current_user()
    if user["role"] == "admin":
        return redirect(url_for("admin_dashboard"))

    db = get_db()
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    city = request.args.get("city", "").strip()
    only_available = request.args.get("available", "")

    sql = "SELECT * FROM cars WHERE 1=1"
    params = []
    if q:
        sql += " AND (lower(brand) LIKE ? OR lower(model) LIKE ? OR lower(plate_number) LIKE ? OR lower(description) LIKE ?)"
        like = f"%{q.lower()}%"
        params.extend([like, like, like, like])
    if category:
        sql += " AND category = ?"
        params.append(category)
    if city:
        sql += " AND city = ?"
        params.append(city)
    if only_available == "1":
        sql += " AND status = 'available'"
    sql += " ORDER BY CASE status WHEN 'available' THEN 0 WHEN 'rented' THEN 1 ELSE 2 END, daily_price ASC"

    cars = db.execute(sql, params).fetchall()
    categories = [r["category"] for r in db.execute("SELECT DISTINCT category FROM cars ORDER BY category").fetchall()]
    cities = [r["city"] for r in db.execute("SELECT DISTINCT city FROM cars ORDER BY city").fetchall()]

    my_rentals = db.execute(
        """SELECT r.*, c.brand, c.model, c.plate_number, c.category, c.year,
                  (SELECT COUNT(*) FROM payments p WHERE p.rental_id = r.id) AS paid_count
           FROM rentals r
           JOIN cars c ON r.car_id = c.id
           WHERE r.user_id = ?
           ORDER BY r.id DESC""",
        (user["id"],),
    ).fetchall()

    my_payments = db.execute(
        """SELECT p.*, r.contract_number, c.brand, c.model
           FROM payments p
           JOIN rentals r ON p.rental_id = r.id
           JOIN cars c ON r.car_id = c.id
           WHERE p.user_id = ?
           ORDER BY p.id DESC""",
        (user["id"],),
    ).fetchall()

    total_paid = sum(p["amount"] for p in my_payments)
    active_count = sum(1 for r in my_rentals if r["status"] in ("pending", "active"))
    available_cars_count = db.execute("SELECT COUNT(*) FROM cars WHERE status = 'available'").fetchone()[0]

    today_str = date.today().strftime("%Y-%m-%d")
    end_default_str = (date.today() + timedelta(days=3)).strftime("%Y-%m-%d")
    service_health = check_pricing_service_health()

    return render_template(
        "client_dashboard.html",
        user=user,
        cars=cars,
        categories=categories,
        cities=cities,
        my_rentals=my_rentals,
        my_payments=my_payments,
        total_paid=total_paid,
        active_count=active_count,
        available_cars_count=available_cars_count,
        q=q,
        selected_category=category,
        selected_city=city,
        only_available=only_available,
        today_str=today_str,
        end_default_str=end_default_str,
        service_health=service_health,
    )


@app.route("/rentals/create", methods=["POST"])
@login_required
def create_rental():
    user = get_current_user()
    db = get_db()

    car_id = request.form.get("car_id", type=int)
    start_date = request.form.get("start_date", "").strip()
    end_date = request.form.get("end_date", "").strip()
    insurance = request.form.get("insurance") == "on"
    child_seat = request.form.get("child_seat") == "on"
    gps = request.form.get("gps") == "on"
    notes = request.form.get("notes", "").strip()

    car = db.execute("SELECT * FROM cars WHERE id = ?", (car_id,)).fetchone()
    if not car:
        flash("Tanlangan avtomobil topilmadi.", "danger")
        return redirect(url_for("client_dashboard"))

    if car["status"] != "available":
        flash("Ushbu avtomobil hozirda ijaraga berilgan yoki texnik ko'rikda.", "warning")
        return redirect(url_for("client_dashboard"))

    try:
        calc = calculate_rental_price(
            daily_price=car["daily_price"],
            start_date=start_date,
            end_date=end_date,
            category=car["category"],
            insurance=insurance,
            child_seat=child_seat,
            gps=gps,
        )
    except ValueError as err:
        flash(str(err), "danger")
        return redirect(url_for("client_dashboard"))

    contract_number = f"AR-{datetime.now().strftime('%Y')}-{random.randint(2000, 9999)}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    db.execute(
        """INSERT INTO rentals (
            contract_number, user_id, car_id, start_date, end_date, days, daily_rate,
            insurance_included, child_seat, gps_included, base_amount,
            discount_percent, discount_amount, extras_amount, total_price,
            pricing_source, status, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
        (
            contract_number, user["id"], car["id"], start_date, end_date,
            calc["days"], calc["adjusted_daily_price"],
            1 if insurance else 0, 1 if child_seat else 0, 1 if gps else 0,
            calc["base_amount"], calc["discount_percent"], calc["discount_amount"],
            calc["extras_amount"], calc["total_price"], calc["pricing_source"],
            notes, now,
        ),
    )
    db.commit()

    src_label = "Mikroservis REST API" if calc["pricing_source"] == "microservice" else "Lokal zaxira moduli"
    flash(
        f"Ijara shartnomasi ({contract_number}) yuborildi! Jami summa: {format_som(calc['total_price'])} "
        f"(Hisoblash manbai: {src_label}, {calc['response_time_ms']} ms).",
        "success",
    )
    return redirect(url_for("client_dashboard") + "#contracts")


@app.route("/rentals/<int:rental_id>/cancel", methods=["POST"])
@login_required
def cancel_my_rental(rental_id):
    user = get_current_user()
    db = get_db()
    rental = db.execute("SELECT * FROM rentals WHERE id = ? AND user_id = ?", (rental_id, user["id"])).fetchone()
    if not rental:
        flash("Shartnoma topilmadi.", "danger")
        return redirect(url_for("client_dashboard"))
    if rental["status"] != "pending":
        flash("Faqat kutilayotgan arizalarni bekor qilish mumkin.", "warning")
        return redirect(url_for("client_dashboard"))

    db.execute("UPDATE rentals SET status = 'cancelled' WHERE id = ?", (rental_id,))
    db.commit()
    flash(f"{rental['contract_number']} raqamli ariza bekor qilindi.", "info")
    return redirect(url_for("client_dashboard") + "#contracts")


@app.route("/payments/create", methods=["POST"])
@login_required
def create_payment():
    user = get_current_user()
    db = get_db()
    rental_id = request.form.get("rental_id", type=int)
    method = request.form.get("method", "Payme").strip()

    rental = db.execute("SELECT * FROM rentals WHERE id = ? AND user_id = ?", (rental_id, user["id"])).fetchone()
    if not rental:
        flash("To'lov uchun shartnoma topilmadi.", "danger")
        return redirect(url_for("client_dashboard"))

    already = db.execute("SELECT id FROM payments WHERE rental_id = ?", (rental_id,)).fetchone()
    if already:
        flash("Ushbu shartnoma bo'yicha to'lov allaqachon amalga oshirilgan.", "warning")
        return redirect(url_for("client_dashboard") + "#payments")

    txn_id = f"TXN-{datetime.now().strftime('%Y%m%d')}-{random.randint(1000, 9999)}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    db.execute(
        """INSERT INTO payments (rental_id, user_id, amount, method, transaction_id, paid_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (rental["id"], user["id"], rental["total_price"], method, txn_id, now),
    )
    db.commit()
    flash(f"To'lov qabul qilindi! Tranzaksiya ID: {txn_id} ({format_som(rental['total_price'])}).", "success")
    return redirect(url_for("client_dashboard") + "#payments")


# ----------------- Administrator boshqaruv paneli (To'liq CRUD) -----------------

@app.route("/admin")
@admin_required
def admin_dashboard():
    user = get_current_user()
    db = get_db()
    q = request.args.get("q", "").strip()

    cars_sql = "SELECT * FROM cars"
    cars_params = []
    if q:
        cars_sql += " WHERE lower(brand) LIKE ? OR lower(model) LIKE ? OR lower(plate_number) LIKE ? OR lower(city) LIKE ?"
        like = f"%{q.lower()}%"
        cars_params.extend([like, like, like, like])
    cars_sql += " ORDER BY id DESC"
    cars = db.execute(cars_sql, cars_params).fetchall()

    rentals = db.execute(
        """SELECT r.*, u.full_name, u.phone, u.driver_license, c.brand, c.model, c.plate_number
           FROM rentals r
           JOIN users u ON r.user_id = u.id
           JOIN cars c ON r.car_id = c.id
           ORDER BY r.id DESC"""
    ).fetchall()

    clients = db.execute(
        """SELECT u.*,
                  (SELECT COUNT(*) FROM rentals r WHERE r.user_id = u.id) AS rental_count
           FROM users u
           WHERE u.role = 'client'
           ORDER BY u.id DESC"""
    ).fetchall()

    payments = db.execute(
        """SELECT p.*, u.full_name, r.contract_number, c.brand, c.model
           FROM payments p
           JOIN users u ON p.user_id = u.id
           JOIN rentals r ON p.rental_id = r.id
           JOIN cars c ON r.car_id = c.id
           ORDER BY p.id DESC"""
    ).fetchall()

    stats = {
        "total_cars": db.execute("SELECT COUNT(*) FROM cars").fetchone()[0],
        "available_cars": db.execute("SELECT COUNT(*) FROM cars WHERE status = 'available'").fetchone()[0],
        "rented_cars": db.execute("SELECT COUNT(*) FROM cars WHERE status = 'rented'").fetchone()[0],
        "pending_rentals": db.execute("SELECT COUNT(*) FROM rentals WHERE status = 'pending'").fetchone()[0],
        "total_clients": len(clients),
        "total_revenue": db.execute("SELECT COALESCE(SUM(amount), 0) FROM payments").fetchone()[0],
    }

    service_health = check_pricing_service_health()

    return render_template(
        "admin_dashboard.html",
        user=user,
        cars=cars,
        rentals=rentals,
        clients=clients,
        payments=payments,
        stats=stats,
        q=q,
        service_health=service_health,
    )


@app.route("/admin/cars/add", methods=["POST"])
@admin_required
def admin_add_car():
    db = get_db()
    brand = request.form.get("brand", "").strip()
    model = request.form.get("model", "").strip()
    year = request.form.get("year", type=int) or 2025
    plate_number = request.form.get("plate_number", "").strip().upper()
    category = request.form.get("category", "Komfort").strip()
    transmission = request.form.get("transmission", "Avtomat").strip()
    fuel_type = request.form.get("fuel_type", "Benzin").strip()
    seats = request.form.get("seats", type=int) or 5
    daily_price = request.form.get("daily_price", type=int) or 0
    city = request.form.get("city", "Samarqand").strip()
    description = request.form.get("description", "").strip()

    if not brand or not model or not plate_number or daily_price <= 0:
        flash("Marka, model, davlat raqami va kunlik narxni to'g'ri kiriting.", "danger")
        return redirect(url_for("admin_dashboard") + "#cars")

    exists = db.execute("SELECT id FROM cars WHERE plate_number = ?", (plate_number,)).fetchone()
    if exists:
        flash(f"{plate_number} davlat raqamli avtomobil bazada allaqachon mavjud.", "danger")
        return redirect(url_for("admin_dashboard") + "#cars")

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    db.execute(
        """INSERT INTO cars (brand, model, year, plate_number, category, transmission,
           fuel_type, seats, daily_price, city, status, description, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'available', ?, ?)""",
        (brand, model, year, plate_number, category, transmission, fuel_type, seats, daily_price, city, description, now),
    )
    db.commit()
    flash(f"{brand} {model} ({plate_number}) katalogga qo'shildi.", "success")
    return redirect(url_for("admin_dashboard") + "#cars")


@app.route("/admin/cars/<int:car_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_edit_car(car_id):
    db = get_db()
    car = db.execute("SELECT * FROM cars WHERE id = ?", (car_id,)).fetchone()
    if not car:
        flash("Avtomobil topilmadi.", "danger")
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        brand = request.form.get("brand", "").strip()
        model = request.form.get("model", "").strip()
        year = request.form.get("year", type=int) or car["year"]
        plate_number = request.form.get("plate_number", "").strip().upper()
        category = request.form.get("category", car["category"]).strip()
        transmission = request.form.get("transmission", car["transmission"]).strip()
        fuel_type = request.form.get("fuel_type", car["fuel_type"]).strip()
        seats = request.form.get("seats", type=int) or car["seats"]
        daily_price = request.form.get("daily_price", type=int) or car["daily_price"]
        city = request.form.get("city", car["city"]).strip()
        status = request.form.get("status", car["status"]).strip()
        description = request.form.get("description", "").strip()

        db.execute(
            """UPDATE cars
               SET brand=?, model=?, year=?, plate_number=?, category=?, transmission=?,
                   fuel_type=?, seats=?, daily_price=?, city=?, status=?, description=?
               WHERE id=?""",
            (brand, model, year, plate_number, category, transmission, fuel_type,
             seats, daily_price, city, status, description, car_id),
        )
        db.commit()
        flash(f"{brand} {model} ma'lumotlari yangilandi.", "success")
        return redirect(url_for("admin_dashboard") + "#cars")

    return render_template("car_edit.html", user=get_current_user(), car=car)


@app.route("/admin/cars/<int:car_id>/delete", methods=["POST"])
@admin_required
def admin_delete_car(car_id):
    db = get_db()
    car = db.execute("SELECT * FROM cars WHERE id = ?", (car_id,)).fetchone()
    if car:
        db.execute("DELETE FROM cars WHERE id = ?", (car_id,))
        db.commit()
        flash(f"{car['brand']} {car['model']} katalogdan o'chirildi.", "info")
    return redirect(url_for("admin_dashboard") + "#cars")


@app.route("/admin/rentals/<int:rental_id>/status", methods=["POST"])
@admin_required
def admin_update_rental_status(rental_id):
    db = get_db()
    new_status = request.form.get("status", "").strip()
    if new_status not in ("active", "completed", "cancelled"):
        flash("Noto'g'ri holat tanlandi.", "danger")
        return redirect(url_for("admin_dashboard"))

    rental = db.execute("SELECT * FROM rentals WHERE id = ?", (rental_id,)).fetchone()
    if not rental:
        flash("Shartnoma topilmadi.", "danger")
        return redirect(url_for("admin_dashboard"))

    db.execute("UPDATE rentals SET status = ? WHERE id = ?", (new_status, rental_id))
    if new_status == "active":
        db.execute("UPDATE cars SET status = 'rented' WHERE id = ?", (rental["car_id"],))
    elif new_status in ("completed", "cancelled"):
        db.execute("UPDATE cars SET status = 'available' WHERE id = ?", (rental["car_id"],))
    db.commit()

    labels = {"active": "Faollashtirildi", "completed": "Yakunlandi", "cancelled": "Bekor qilindi"}
    flash(f"{rental['contract_number']} shartnomasi holati yangilandi: {labels[new_status]}.", "success")
    return redirect(url_for("admin_dashboard") + "#rentals")


@app.route("/admin/rentals/<int:rental_id>/delete", methods=["POST"])
@admin_required
def admin_delete_rental(rental_id):
    db = get_db()
    rental = db.execute("SELECT * FROM rentals WHERE id = ?", (rental_id,)).fetchone()
    if rental:
        if rental["status"] == "active":
            db.execute("UPDATE cars SET status = 'available' WHERE id = ?", (rental["car_id"],))
        db.execute("DELETE FROM rentals WHERE id = ?", (rental_id,))
        db.commit()
        flash(f"{rental['contract_number']} shartnomasi o'chirildi.", "info")
    return redirect(url_for("admin_dashboard") + "#rentals")


# ----------------- REST API nuqtalari (Frontend va Mikroservis integratsiyasi) -----------------

@app.route("/api/cars")
def api_cars():
    db = get_db()
    status = request.args.get("status")
    if status:
        rows = db.execute("SELECT * FROM cars WHERE status = ? ORDER BY daily_price ASC", (status,)).fetchall()
    else:
        rows = db.execute("SELECT * FROM cars ORDER BY id ASC").fetchall()
    return jsonify({
        "count": len(rows),
        "cars": [dict(r) for r in rows],
    })


@app.route("/api/pricing/calculate", methods=["POST"])
def api_pricing_calculate():
    data = request.get_json(silent=True) or {}
    try:
        result = calculate_rental_price(
            daily_price=data.get("daily_price", 0),
            start_date=data.get("start_date", ""),
            end_date=data.get("end_date", ""),
            category=data.get("category", "Komfort"),
            insurance=bool(data.get("insurance", False)),
            child_seat=bool(data.get("child_seat", False)),
            gps=bool(data.get("gps", False)),
        )
        return jsonify(result), 200
    except ValueError as err:
        return jsonify({"error": str(err)}), 400


@app.route("/api/benchmark")
def api_benchmark():
    """Monolit lokal hisoblash va tashqi Mikroservis REST API tezligini taqqoslaydi."""
    sample_start = date.today().strftime("%Y-%m-%d")
    sample_end = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")

    local_res = calculate_price_local(
        daily_price=520000,
        start_date=sample_start,
        end_date=sample_end,
        category="Krossover",
        insurance=True,
        child_seat=False,
        gps=True,
    )
    remote_res = calculate_rental_price(
        daily_price=520000,
        start_date=sample_start,
        end_date=sample_end,
        category="Krossover",
        insurance=True,
        child_seat=False,
        gps=True,
    )
    health = check_pricing_service_health()

    return jsonify({
        "microservice_status": health,
        "monolith_local": {
            "total_price": local_res["total_price"],
            "response_time_ms": local_res["response_time_ms"],
            "source": local_res["pricing_source"],
        },
        "modernized_service": {
            "total_price": remote_res["total_price"],
            "response_time_ms": remote_res["response_time_ms"],
            "source": remote_res["pricing_source"],
        },
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "False").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
