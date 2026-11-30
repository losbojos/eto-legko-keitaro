from fastapi import FastAPI, HTTPException

from app.keitaro import keitaro

app = FastAPI(title="Keitaro wrapper")


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/offers")
async def offers():
    """Прокси к Keitaro: список офферов из трекера."""
    try:
        return await keitaro.list_offers()
    except Exception as exc:
        # 502 = «наш сервер жив, но внешний API не ответил нормально»
        raise HTTPException(status_code=502, detail=str(exc)) from exc
