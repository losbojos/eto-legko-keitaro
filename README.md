# Обёртка над Keitaro (тестовое)

FastAPI + SQLAlchemy + SQLite. Создаватор кампаний и редактор офферов в потоках.

## Настройка

1. Python 3.12+, Node не обязателен (UI — статический HTML).
2. Скопируй `.env.example` → `.env` и укажи URL + API-ключ из админки Keitaro.

```env
KEITARO_URL=https://keitaro-for-tests.etolegko.com
KEITARO_API_KEY=your_key
```

## Миграции и запуск

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Создаватор: http://127.0.0.1:8000/
- Редактор: http://127.0.0.1:8000/editor
- API docs: http://127.0.0.1:8000/docs

База: `backend/adrobot.db` (в git не попадает).

## Возможности

1. **New campaign** — name, geo, offer → кампания с 2 потоками (geo→Google, остальное→оффер), domain/group/source из API.
2. **Editor** — Fetch streams, add/remove/bring back, pin долей, Push / Cancel.
