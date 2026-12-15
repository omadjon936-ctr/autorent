# AutoRent — Avtomobillar Ijarasi Axborot Tizimi (7-variant)

**Bajardi:** Shoturayev Azizbek  
**Fan:** Bulutli texnologiyalar (1-, 2- va 3-mustaqil ta'lim topshiriqlari)

## Loyiha tuzilmasi
- `app.py`, `database.py`, `pricing_client.py` — Asosiy monolit web-ilova (Flask + SQLite, 4 ta bog'langan jadval)
- `Dockerfile`, `.dockerignore`, `docker-compose.yml` — Konteynerlashtirish (2-mustaqil ish)
- `.github/workflows/ci-cd.yml` — GitHub Actions CI/CD avtomatik test va deploy konveyeri (2-mustaqil ish)
- `pricing-service/` — «Ijara narxini hisoblash» alohida mikroservisi va REST API (3-mustaqil ish)
- `tests/test_app.py` va `pricing-service/test_pricing.py` — Pytest avtomatik testlari

## Lokal ishga tushirish (Windows / VS Code)

### 1. Kutubxonalarni o'rnatish
```bash
python -m pip install -r requirements.txt
```

### 2. Mikroservisni ishga tushirish (1-terminal)
```bash
cd pricing-service
python app.py
```
Mikroservis manzili: `http://127.0.0.1:5001`

### 3. Asosiy ilovani ishga tushirish (2-terminal)
```bash
python app.py
```
Brauzerda oching: `http://127.0.0.1:5000`

*(Eslatma: Mikroservis ishga tushirilmagan bo'lsa ham, asosiy ilova lokal zaxira rejimida xatosiz ishlaydi.)*

## Sinov hisoblari (Yagona kirish oynasi — rol avtomatik aniqlanadi)
- **Administrator:** Login: `admin@autorent.uz` | Parol: `admin123`
- **Mijoz 1:** Login: `jasur@autorent.uz` | Parol: `client123`
- **Mijoz 2:** Login: `madina@autorent.uz` | Parol: `client123`

## Render bulutli platformasiga joylashtirish
1. `autorent` papkasi ichidagi barcha fayllarni GitHub repozitoriysiga yuklang.
2. **Mikroservis (3-ish):** Render'da *New Web Service* yarating -> **Root Directory:** `pricing-service` -> **Runtime:** `Docker` (yoki Python: `gunicorn --bind 0.0.0.0:$PORT app:app`). Tayyor URL ni nusxalang (masalan: `https://autorent-pricing-service.onrender.com`).
3. **Asosiy ilova (1-2-ish):** Render'da ikkinchi *New Web Service* yarating -> **Root Directory:** bo'sh qoldiring -> **Runtime:** `Docker`.
   - **Environment Variables** bo'limiga quyidagilarni kiriting:
     - `SECRET_KEY` = `autorent-super-secret-2026`
     - `FLASK_DEBUG` = `False`
     - `PRICING_SERVICE_URL` = *(2-qadamdagi mikroservis URL manzili)*
