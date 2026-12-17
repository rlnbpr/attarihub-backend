# AttariHub Back-End (FastAPI + SQLite)

Server-side implementation of AttariHub Phase 1 per `docs/` — modeled on LalehzarHub (`models → services → api` layering), using SQLite and Toman amounts.

## Run

```powershell
cd D:\my-projects\AttariHub\back-end
python -m pip install -r requirements.txt
Copy-Item .env.example .env   # put real values in .env (never commit it)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- Interactive API docs: http://127.0.0.1:8000/docs
- On server startup: tables are created, **one record is seeded in the `tenant` table** (slug=`attarihub`), and **7 sample products** are attached to that tenant. Every new product (from the admin bot or the service layer) is automatically attached to the same default tenant.
- Manual seed (without running the server): `python scripts/seed.py`

## Bale bot (token only)

In `.env` this is all that is required (token from `@botfather` in Bale):

```ini
BALE_BOT_TOKEN=<token>
ADMIN_BALE_IDS=<admin numeric Bale ID>
```

```powershell
python run_bale_bot.py
```

The bot runs on long polling (no domain/SSL needed). Webhook mode is also available: `POST /api/v1/bale/webhook`.

## Tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
```

## Key contracts

- All amounts are **integer Toman** (`*_toman`) — in input, API, and orders.
- Customer-facing output (web and bot) never reveals `tenant_id` or exact stock (only `is_available`).
- Product/price/stock writes happen only through the admin bot (`ADMIN_BALE_IDS`); there is no public catalog-write endpoint.
- Card-to-card payment; the customer's full card number is never stored. Stock is deducted at admin **payment verification** (assumption A-06/OQ-05).
- Phone login has no OTP in Phase 1 (`phone_verified=false`) — registered risk BR-16/OQ-02.
- Email login: 15-minute single-use token (hash only in the database), sent via Resend from the server. If `RESEND_API_KEY` is unset and the environment is development, the token is returned in the response (`dev_token`) for testing — never in production.

Database/API design details: `../docs/07-backend-implementation.md`; frontend integration guide: `../docs/08-frontend-api-integration.md`
