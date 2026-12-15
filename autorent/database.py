"""
AutoRent — Avtomobillar ijarasi tizimi ma'lumotlar bazasi moduli.
SQLite relyatsion bazasida 4 ta o'zaro bog'langan jadvalni boshqaradi:
1. users    — foydalanuvchilar (mijoz va administrator)
2. cars     — avtomobillar katalogi
3. rentals  — ijara shartnomalari (users va cars jadvallariga bog'langan)
4. payments — to'lovlar va elektron cheklar (rentals va users ga bog'langan)
"""
import os
import sqlite3
from datetime import datetime
from flask import g
from werkzeug.security import generate_password_hash, check_password_hash


def get_db_path():
    return os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "autorent.db"))


def get_db():
    if "db" not in g:
        db = sqlite3.connect(get_db_path())
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        g.db = db
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Jadvallarni yaratadi va dastlabki namuna ma'lumotlarni kiritadi."""
    db = sqlite3.connect(get_db_path())
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    cur = db.cursor()

    cur.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            phone TEXT NOT NULL,
            driver_license TEXT DEFAULT '',
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'client' CHECK (role IN ('client', 'admin')),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS cars (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand TEXT NOT NULL,
            model TEXT NOT NULL,
            year INTEGER NOT NULL,
            plate_number TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL,
            transmission TEXT NOT NULL,
            fuel_type TEXT NOT NULL,
            seats INTEGER NOT NULL DEFAULT 5,
            daily_price INTEGER NOT NULL,
            city TEXT NOT NULL DEFAULT 'Samarqand',
            status TEXT NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'rented', 'maintenance')),
            description TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS rentals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contract_number TEXT NOT NULL UNIQUE,
            user_id INTEGER NOT NULL,
            car_id INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            days INTEGER NOT NULL,
            daily_rate INTEGER NOT NULL,
            insurance_included INTEGER NOT NULL DEFAULT 0,
            child_seat INTEGER NOT NULL DEFAULT 0,
            gps_included INTEGER NOT NULL DEFAULT 0,
            base_amount INTEGER NOT NULL,
            discount_percent INTEGER NOT NULL DEFAULT 0,
            discount_amount INTEGER NOT NULL DEFAULT 0,
            extras_amount INTEGER NOT NULL DEFAULT 0,
            total_price INTEGER NOT NULL,
            pricing_source TEXT NOT NULL DEFAULT 'local',
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'active', 'completed', 'cancelled')),
            notes TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
            FOREIGN KEY (car_id) REFERENCES cars (id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rental_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            method TEXT NOT NULL,
            transaction_id TEXT NOT NULL UNIQUE,
            paid_at TEXT NOT NULL,
            FOREIGN KEY (rental_id) REFERENCES rentals (id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        );
    """)

    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    # Dastlabki foydalanuvchilar
    user_count = cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count == 0:
        seed_users = [
            (
                "Shoturayev Azizbek",
                "admin@autorent.uz",
                "+998 90 100-07-07",
                "ADM-0001",
                generate_password_hash("admin123"),
                "admin",
                now,
            ),
            (
                "Karimov Jasur",
                "jasur@autorent.uz",
                "+998 91 555-12-34",
                "AF 4589210",
                generate_password_hash("client123"),
                "client",
                now,
            ),
            (
                "Raximova Madina",
                "madina@autorent.uz",
                "+998 93 777-44-22",
                "AF 7821045",
                generate_password_hash("client123"),
                "client",
                now,
            ),
        ]
        cur.executemany(
            """INSERT INTO users (full_name, email, phone, driver_license, password_hash, role, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            seed_users,
        )

    # Dastlabki avtomobillar katalogi
    car_count = cur.execute("SELECT COUNT(*) FROM cars").fetchone()[0]
    if car_count == 0:
        seed_cars = [
            (
                "Chevrolet", "Cobalt", 2024, "30 A 771 AA", "Ekonom",
                "Avtomat", "Benzin/Metan", 5, 280000, "Samarqand", "available",
                "Shahar ichida yurish uchun tejamkor va keng yukxonali sedan, konditsioner va Bluetooth mavjud.",
                now,
            ),
            (
                "Chevrolet", "Gentra (Lacetti)", 2023, "30 B 405 BB", "Komfort",
                "Avtomat", "Benzin", 5, 340000, "Samarqand", "available",
                "Uzoq safarlar uchun qulay salon, kruiz-nazorat, orqa kamera va ABS tizimi.",
                now,
            ),
            (
                "Chevrolet", "Tracker 2", 2025, "01 C 882 CC", "Krossover",
                "Avtomat", "Benzin", 5, 520000, "Toshkent", "available",
                "Zamonaviy krossover, panorama lyuk, Apple CarPlay, iqlim nazorati.",
                now,
            ),
            (
                "Chevrolet", "Malibu 2 Turbo", 2024, "30 D 010 DD", "Biznes",
                "Avtomat", "Benzin", 5, 750000, "Samarqand", "rented",
                "Biznes toifasidagi premium sedan, charm salon, o'rindiq isitish va yuqori qulaylik.",
                now,
            ),
            (
                "KIA", "K5", 2025, "01 E 505 EE", "Biznes",
                "Avtomat", "Benzin", 5, 820000, "Toshkent", "available",
                "Sportcha dizayn, 360 daraja kamera, raqamli panel va adaptiv kruiz-nazorat.",
                now,
            ),
            (
                "BYD", "Song Plus Champion", 2025, "30 F 909 FF", "Elektromobil",
                "Avtomat", "Elektr", 5, 680000, "Samarqand", "available",
                "Bir quvvatda 520 km masofa, sokin harakat, 15.6 dyuymli aylanuvchi ekran.",
                now,
            ),
            (
                "Hyundai", "Elantra", 2024, "01 H 321 HH", "Komfort",
                "Avtomat", "Benzin", 5, 460000, "Buxoro", "available",
                "Yumshoq yurish, tejamkor dvigatel, zamonaviy xavfsizlik yostiqchalari.",
                now,
            ),
            (
                "Toyota", "Land Cruiser Prado", 2024, "30 K 707 KK", "Premium SUV",
                "Avtomat", "Benzin", 7, 1350000, "Samarqand", "available",
                "7 o'rinli to'liq uzatmali yo'ltanlamas, tog'li hududlar va VIP safarlar uchun.",
                now,
            ),
        ]
        cur.executemany(
            """INSERT INTO cars (brand, model, year, plate_number, category, transmission, fuel_type,
               seats, daily_price, city, status, description, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            seed_cars,
        )

    # Dastlabki ijara shartnomalari va to'lovlar
    rental_count = cur.execute("SELECT COUNT(*) FROM rentals").fetchone()[0]
    if rental_count == 0:
        jasur = cur.execute("SELECT id FROM users WHERE email = ?", ("jasur@autorent.uz",)).fetchone()
        madina = cur.execute("SELECT id FROM users WHERE email = ?", ("madina@autorent.uz",)).fetchone()
        malibu = cur.execute("SELECT id FROM cars WHERE plate_number = ?", ("30 D 010 DD",)).fetchone()
        cobalt = cur.execute("SELECT id FROM cars WHERE plate_number = ?", ("30 A 771 AA",)).fetchone()

        if jasur and malibu:
            cur.execute(
                """INSERT INTO rentals (
                    contract_number, user_id, car_id, start_date, end_date, days, daily_rate,
                    insurance_included, child_seat, gps_included, base_amount,
                    discount_percent, discount_amount, extras_amount, total_price,
                    pricing_source, status, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "AR-2026-1001", jasur["id"], malibu["id"],
                    "2026-12-14", "2026-12-18", 4, 750000,
                    1, 0, 1, 3000000,
                    5, 150000, 200000, 3050000,
                    "microservice", "active", "Xizmat safari uchun bron qilindi.", now,
                ),
            )
            r1_id = cur.lastrowid
            cur.execute(
                """INSERT INTO payments (rental_id, user_id, amount, method, transaction_id, paid_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (r1_id, jasur["id"], 3050000, "Payme", "TXN-20261214-8841", now),
            )

        if madina and cobalt:
            cur.execute(
                """INSERT INTO rentals (
                    contract_number, user_id, car_id, start_date, end_date, days, daily_rate,
                    insurance_included, child_seat, gps_included, base_amount,
                    discount_percent, discount_amount, extras_amount, total_price,
                    pricing_source, status, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "AR-2026-1002", madina["id"], cobalt["id"],
                    "2026-12-20", "2026-12-23", 3, 280000,
                    1, 1, 0, 840000,
                    5, 42000, 165000, 963000,
                    "microservice", "pending", "Samarqand shahar bo'ylab sayohat.", now,
                ),
            )

    db.commit()
    db.close()


def verify_user(login_input, password):
    """Email yoki telefon orqali foydalanuvchini topib, parolni tekshiradi."""
    db = get_db()
    cleaned = login_input.strip().lower()
    user = db.execute(
        "SELECT * FROM users WHERE lower(email) = ? OR replace(phone, ' ', '') = ?",
        (cleaned, login_input.strip().replace(" ", "")),
    ).fetchone()
    if user and check_password_hash(user["password_hash"], password):
        return user
    return None


def get_user_by_id(user_id):
    db = get_db()
    return db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
