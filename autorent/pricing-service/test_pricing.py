import os
import sys
import importlib.util

SERVICE_APP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
spec = importlib.util.spec_from_file_location("pricing_service_app", SERVICE_APP_PATH)
pricing_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pricing_module)


def test_pricing_health():
    client = pricing_module.app.test_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["service"] == "autorent-pricing-service"


def test_pricing_tariffs():
    client = pricing_module.app.test_client()
    resp = client.get("/api/v1/pricing/tariffs")
    assert resp.status_code == 200
    assert resp.get_json()["currency"] == "UZS"


def test_pricing_calculate_with_discount():
    client = pricing_module.app.test_client()
    resp = client.post(
        "/api/v1/pricing/calculate",
        json={
            "daily_price": 500000,
            "start_date": "2026-12-01",
            "end_date": "2026-12-15",
            "category": "Ekonom",
            "insurance": True,
            "child_seat": False,
            "gps": False,
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["days"] == 14
    assert data["discount_percent"] == 20
    assert data["total_price"] == (500000 * 14) - int(500000 * 14 * 0.20) + (35000 * 14)
