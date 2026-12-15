import os
import sys
import tempfile
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


@pytest.fixture
def client():
    fd, db_file = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.environ["DB_PATH"] = db_file
    os.environ["PRICING_SERVICE_URL"] = ""

    from database import init_db
    init_db()
    from app import app
    app.config["TESTING"] = True

    with app.test_client() as test_client:
        yield test_client

    if os.path.exists(db_file):
        os.remove(db_file)


def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["cars_in_db"] >= 1


def test_login_page_loads(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    assert b"AUTORENT" in resp.data


def test_unified_login_auto_detects_roles(client):
    # Admin login
    resp = client.post(
        "/login",
        data={"login": "admin@autorent.uz", "password": "admin123"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert "/admin" in resp.headers["Location"]

    client.get("/logout")

    # Client login
    resp2 = client.post(
        "/login",
        data={"login": "jasur@autorent.uz", "password": "client123"},
        follow_redirects=False,
    )
    assert resp2.status_code == 302
    assert "/client" in resp2.headers["Location"]


def test_api_cars_and_pricing_calculation(client):
    cars_resp = client.get("/api/cars")
    assert cars_resp.status_code == 200
    assert cars_resp.get_json()["count"] >= 5

    calc_resp = client.post(
        "/api/pricing/calculate",
        json={
            "daily_price": 300000,
            "start_date": "2026-12-20",
            "end_date": "2026-12-27",
            "category": "Komfort",
            "insurance": True,
            "child_seat": False,
            "gps": True,
        },
    )
    assert calc_resp.status_code == 200
    body = calc_resp.get_json()
    assert body["days"] == 7
    assert body["discount_percent"] == 12
    assert body["total_price"] == (300000 * 7) - int(round(300000 * 7 * 0.12)) + (35000 + 15000) * 7


def test_admin_car_crud(client):
    client.post("/login", data={"login": "admin@autorent.uz", "password": "admin123"})
    resp = client.post(
        "/admin/cars/add",
        data={
            "brand": "Chevrolet",
            "model": "Onix Turbo",
            "year": 2025,
            "plate_number": "30 Z 999 ZZ",
            "category": "Komfort",
            "transmission": "Avtomat",
            "fuel_type": "Benzin",
            "seats": 5,
            "daily_price": 390000,
            "city": "Samarqand",
            "description": "Test avtomobil",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"30 Z 999 ZZ" in resp.data
