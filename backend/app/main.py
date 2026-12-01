from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.deps import get_db
from app.keitaro import keitaro
from app.schemas import (
    AddOfferRequest,
    CreateCampaignRequest,
    CreateCampaignResponse,
    PinOfferRequest,
)
from app.services.creator import create_campaign_with_streams
from app.services import editor as editor_service

app = FastAPI(title="Keitaro wrapper")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Нет static/index.html")
    return FileResponse(index_file)


@app.get("/editor")
def editor_page():
    page = STATIC_DIR / "editor.html"
    if not page.exists():
        raise HTTPException(status_code=404, detail="Нет static/editor.html")
    return FileResponse(page)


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


@app.post("/api/campaigns/{keitaro_campaign_id}/fetch")
async def fetch_streams(keitaro_campaign_id: int, db: Session = Depends(get_db)):
    return await editor_service.fetch_streams(db, keitaro, keitaro_campaign_id)


@app.get("/api/campaigns/{keitaro_campaign_id}")
def get_campaign(keitaro_campaign_id: int, db: Session = Depends(get_db)):
    return editor_service.get_local_campaign(db, keitaro_campaign_id)


@app.post("/api/streams/{stream_id}/offers")
async def add_offer(
    stream_id: int,
    body: AddOfferRequest,
    db: Session = Depends(get_db),
):
    return await editor_service.add_offer(db, keitaro, stream_id, body.offer_id)


@app.delete("/api/streams/{stream_id}/offers/{offer_id}")
def remove_offer(stream_id: int, offer_id: int, db: Session = Depends(get_db)):
    return editor_service.remove_offer(db, stream_id, offer_id)


@app.post("/api/streams/{stream_id}/offers/{offer_id}/bring-back")
def bring_back(stream_id: int, offer_id: int, db: Session = Depends(get_db)):
    return editor_service.bring_back_offer(db, stream_id, offer_id)


@app.post("/api/streams/{stream_id}/offers/{offer_id}/pin")
def pin_offer(
    stream_id: int,
    offer_id: int,
    body: PinOfferRequest,
    db: Session = Depends(get_db),
):
    return editor_service.toggle_pin(db, stream_id, offer_id, body.pinned)


@app.post("/api/streams/{stream_id}/push")
async def push_stream(stream_id: int, db: Session = Depends(get_db)):
    return await editor_service.push_stream(db, keitaro, stream_id)


@app.post("/api/streams/{stream_id}/cancel")
def cancel_stream(stream_id: int, db: Session = Depends(get_db)):
    return editor_service.cancel_stream(db, stream_id)
