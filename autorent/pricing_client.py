"""
AutoRent — Ijara narxini hisoblash mikroservisi (pricing-service) bilan
HTTP/JSON REST API orqali bog'lanish moduli.
Agar tashqi mikroservis vaqtincha mavjud bo'lmasa, avtomatik ravishda
lokal zaxira (fallback) hisoblash rejimiga o'tadi.
"""
import json
import os
import time
from datetime import datetime
from urllib import request as urllib_request
from urllib.error import URLError, HTTPError


# Qo'shimcha xizmatlar kunlik tariflari (so'm)
INSURANCE_DAILY = 35000
CHILD_SEAT_DAILY = 20000
GPS_DAILY = 15000

# Toifa bo'yicha mavsumiy/xizmat koeffitsiyenti
CATEGORY_MULTIPLIER = {
    "Ekonom": 1.0,
    "Komfort": 1.0,
    "Krossover": 1.05,
    "Elektromobil": 0.95,
    "Biznes": 1.08,
    "Premium SUV": 1.12,
}


def compute_days(start_date_str, end_date_str):
    start_dt = datetime.strptime(start_date_str, "%Y-%m-%d").date()
    end_dt = datetime.strptime(end_date_str, "%Y-%m-%d").date()
    delta = (end_dt - start_dt).days
    if delta < 1:
        raise ValueError("Tugash sanasi boshlanish sanasidan kamida 1 kun keyin bo'lishi kerak.")
    if delta > 90:
        raise ValueError("Maksimal ijara muddati 90 kundan oshmasligi kerak.")
    return delta


def calculate_price_local(daily_price, start_date, end_date, category="Komfort",
                          insurance=False, child_seat=False, gps=False):
    """Monolit ichidagi lokal narx hisoblash (zaxira va taqqoslash uchun)."""
    t0 = time.perf_counter()
    days = compute_days(start_date, end_date)
    daily_price = int(daily_price)
    if daily_price <= 0:
        raise ValueError("Kunlik ijara narxi musbat son bo'lishi kerak.")

    multiplier = CATEGORY_MULTIPLIER.get(category, 1.0)
    adjusted_daily = int(round(daily_price * multiplier))
    base_amount = adjusted_daily * days

    # Muddatga bog'liq chegirma tizimi
    if days >= 14:
        discount_percent = 20
    elif days >= 7:
        discount_percent = 12
    elif days >= 3:
        discount_percent = 5
    else:
        discount_percent = 0

    discount_amount = int(round(base_amount * discount_percent / 100))

    extras_breakdown = {}
    extras_amount = 0
    if insurance:
        val = INSURANCE_DAILY * days
        extras_breakdown["KASKO sug'urta"] = val
        extras_amount += val
    if child_seat:
        val = CHILD_SEAT_DAILY * days
        extras_breakdown["Bolalar o'rindig'i"] = val
        extras_amount += val
    if gps:
        val = GPS_DAILY * days
        extras_breakdown["GPS navigator"] = val
        extras_amount += val

    total_price = base_amount - discount_amount + extras_amount
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

    return {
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
        "pricing_source": "local_fallback",
        "service_name": "autorent-monolith-local",
        "response_time_ms": elapsed_ms,
    }


def get_pricing_service_url():
    return os.environ.get("PRICING_SERVICE_URL", "").strip().rstrip("/")


def check_pricing_service_health():
    """Mikroservis /health holatini tekshiradi."""
    base_url = get_pricing_service_url()
    if not base_url:
        return {"online": False, "url": None, "latency_ms": None, "detail": "PRICING_SERVICE_URL sozlanmagan"}

    t0 = time.perf_counter()
    try:
        req = urllib_request.Request(f"{base_url}/health", method="GET")
        with urllib_request.urlopen(req, timeout=2.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            latency = round((time.perf_counter() - t0) * 1000, 2)
            return {
                "online": resp.status == 200,
                "url": base_url,
                "latency_ms": latency,
                "detail": data,
            }
    except (URLError, HTTPError, TimeoutError, OSError, ValueError) as exc:
        return {
            "online": False,
            "url": base_url,
            "latency_ms": None,
            "detail": str(exc),
        }


def calculate_rental_price(daily_price, start_date, end_date, category="Komfort",
                           insurance=False, child_seat=False, gps=False):
    """
    Avval tashqi pricing-service REST API ga so'rov yuboradi.
    Agar mikroservis ishlamayotgan bo'lsa, lokal fallback funksiyasini chaqiradi.
    """
    # Avval kiritilgan sanalar va narxni validatsiya qilamiz
    compute_days(start_date, end_date)

    base_url = get_pricing_service_url()
    if base_url:
        payload = json.dumps({
            "daily_price": int(daily_price),
            "start_date": start_date,
            "end_date": end_date,
            "category": category,
            "insurance": bool(insurance),
            "child_seat": bool(child_seat),
            "gps": bool(gps),
        }).encode("utf-8")

        t0 = time.perf_counter()
        try:
            req = urllib_request.Request(
                f"{base_url}/api/v1/pricing/calculate",
                data=payload,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                method="POST",
            )
            with urllib_request.urlopen(req, timeout=3.0) as resp:
                if resp.status == 200:
                    result = json.loads(resp.read().decode("utf-8"))
                    result["pricing_source"] = "microservice"
                    result["response_time_ms"] = round((time.perf_counter() - t0) * 1000, 2)
                    return result
        except (URLError, HTTPError, TimeoutError, OSError, ValueError):
            pass

    return calculate_price_local(
        daily_price=daily_price,
        start_date=start_date,
        end_date=end_date,
        category=category,
        insurance=insurance,
        child_seat=child_seat,
        gps=gps,
    )
