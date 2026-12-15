"""
AutoRent Pricing Microservice (3-mustaqil ish).
7-variant («Avtomobillar ijarasi tizimi») tarkibidan ajratib olingan
«Ijara narxini hisoblash» mustaqil mikroservisi.
Monolit ilova bilan HTTP/JSON REST API orqali bog'lanadi.
"""
import os
import time
from datetime import datetime
from flask import Flask, request, jsonify

app = Flask(__name__)

INSURANCE_DAILY = 35000
CHILD_SEAT_DAILY = 20000
GPS_DAILY = 15000

CATEGORY_MULTIPLIER = {
    "Ekonom": 1.0,
    "Komfort": 1.0,
    "Krossover": 1.05,
    "Elektromobil": 0.95,
    "Biznes": 1.08,
    "Premium SUV": 1.12,
}

DISCOUNT_TIERS = [
    {"min_days": 14, "discount_percent": 20, "label": "Uzoq muddatli (14+ kun)"},
    {"min_days": 7, "discount_percent": 12, "label": "Haftalik (7-13 kun)"},
    {"min_days": 3, "discount_percent": 5, "label": "Qisqa muddatli (3-6 kun)"},
]


@app.route("/")
def service_home():
    return jsonify({
        "service": "autorent-pricing-service",
        "version": "1.0.0",
        "description": "AutoRent — Ijara narxini hisoblash mustaqil mikroservisi (REST API)",
        "endpoints": {
            "health": "GET /health",
            "tariffs": "GET /api/v1/pricing/tariffs",
            "calculate": "POST /api/v1/pricing/calculate",
        },
    }), 200


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "service": "autorent-pricing-service",
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }), 200


@app.route("/api/v1/pricing/tariffs")
def tariffs():
    return jsonify({
        "service": "autorent-pricing-service",
        "currency": "UZS",
        "extras_daily": {
            "insurance": INSURANCE_DAILY,
            "child_seat": CHILD_SEAT_DAILY,
            "gps": GPS_DAILY,
        },
        "category_multipliers": CATEGORY_MULTIPLIER,
        "discount_tiers": DISCOUNT_TIERS,
    }), 200


@app.route("/api/v1/pricing/calculate", methods=["POST"])
def calculate():
    t0 = time.perf_counter()
    data = request.get_json(silent=True) or {}

    try:
        daily_price = int(data.get("daily_price", 0))
        start_date = str(data.get("start_date", "")).strip()
        end_date = str(data.get("end_date", "")).strip()
        category = str(data.get("category", "Komfort")).strip()
        insurance = bool(data.get("insurance", False))
        child_seat = bool(data.get("child_seat", False))
        gps = bool(data.get("gps", False))

        if daily_price <= 0:
            return jsonify({"error": "daily_price musbat son bo'lishi kerak."}), 400

        start_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
        end_dt = datetime.strptime(end_date, "%Y-%m-%d").date()
        days = (end_dt - start_dt).days
        if days < 1 or days > 90:
            return jsonify({"error": "Ijara muddati 1 kundan 90 kungacha bo'lishi kerak."}), 400
    except (ValueError, TypeError) as exc:
        return jsonify({"error": f"Kiritilgan ma'lumotlarda xatolik: {exc}"}), 400

    multiplier = CATEGORY_MULTIPLIER.get(category, 1.0)
    adjusted_daily = int(round(daily_price * multiplier))
    base_amount = adjusted_daily * days

    discount_percent = 0
    for tier in DISCOUNT_TIERS:
        if days >= tier["min_days"]:
            discount_percent = tier["discount_percent"]
            break

    discount_amount = int(round(base_amount * discount_percent / 100))

    extras_breakdown = {}
    extras_amount = 0
    if insurance:
        extras_breakdown["KASKO sug'urta"] = INSURANCE_DAILY * days
        extras_amount += INSURANCE_DAILY * days
    if child_seat:
        extras_breakdown["Bolalar o'rindig'i"] = CHILD_SEAT_DAILY * days
        extras_amount += CHILD_SEAT_DAILY * days
    if gps:
        extras_breakdown["GPS navigator"] = GPS_DAILY * days
        extras_amount += GPS_DAILY * days

    total_price = base_amount - discount_amount + extras_amount
    processing_ms = round((time.perf_counter() - t0) * 1000, 3)

    return jsonify({
        "service_name": "autorent-pricing-service",
        "days": days,
        "daily_price": daily_price,
        "adjusted_daily_price": adjusted_daily,
        "category": category,
        "category_multiplier": multiplier,
        "base_amount": base_amount,
        "discount_percent": discount_percent,
        "discount_amount": discount_amount,
        "extras_breakdown": extras_breakdown,
        "extras_amount": extras_amount,
        "total_price": total_price,
        "processing_time_ms": processing_ms,
    }), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    app.run(host="0.0.0.0", port=port, debug=False)
