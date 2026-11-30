from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.keitaro import keitaro
from app.schemas import CreateCampaignRequest, CreateCampaignResponse
from app.services.creator import create_campaign_with_streams

app = FastAPI(title="Keitaro wrapper")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Нет frontend/static/index.html")
    return FileResponse(index_file)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/offers")
async def offers(q: str | None = Query(default=None, description="Поиск по имени или id")):
    """Прокси к Keitaro: список офферов (опционально фильтр q)."""
    try:
        items = await keitaro.list_offers()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if q:
        needle = q.strip().lower()
        items = [
            offer
            for offer in items
            if needle in str(offer.get("id", "")).lower()
            or needle in str(offer.get("name", "")).lower()
        ]
    return items


@app.post("/api/campaigns", response_model=CreateCampaignResponse)
async def create_campaign(body: CreateCampaignRequest):
    """Создать кампанию: geo→Google + поток с оффером."""
    try:
        return await create_campaign_with_streams(keitaro, body)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
