"""Редактор потоков: fetch / add / remove / bring back / pin / push / cancel."""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.keitaro import KeitaroClient
from app.models import Campaign, Stream, StreamOffer
from app.weights import redistribute

# список офферов → JSON-строка (чтобы запомнить состояние)
def _snapshot_offers(offers: list[StreamOffer]) -> str:
    payload = [
        {
            "offer_id": o.offer_id,
            "offer_name": o.offer_name,
            "share": o.share,
            "pinned": o.pinned,
            "status": o.status,
        }
        for o in sorted(offers, key=lambda x: x.offer_id)
    ]
    return json.dumps(payload, ensure_ascii=False)

# JSON-строка → список офферов (чтобы восстановить состояние)
def _apply_snapshot(stream: Stream, snapshot_json: str) -> None:
    """Восстановить офферы из snapshot без UNIQUE-конфликта на (stream_id, offer_id)."""
    desired = {
        int(item["offer_id"]): item for item in json.loads(snapshot_json or "[]")
    }
    current = {o.offer_id: o for o in list(stream.offers)}

    for offer_id, offer in list(current.items()):
        if offer_id not in desired:
            stream.offers.remove(offer)

    for offer_id, item in desired.items():
        offer = current.get(offer_id)
        if offer is None:
            offer = StreamOffer(offer_id=offer_id, stream=stream)
            stream.offers.append(offer)
        offer.offer_name = item.get("offer_name", "")
        offer.share = int(item.get("share", 0))
        offer.pinned = bool(item.get("pinned", False))
        offer.status = item.get("status", "active")


# только active офферы в формате для PUT в Keitaro.
def _offer_payload_for_keitaro(offers: list[StreamOffer]) -> list[dict[str, Any]]:
    return [
        {"offer_id": o.offer_id, "share": o.share, "state": "active"}
        for o in offers
        if o.status == "active"
    ]

# _keitaro_active_signature / _snapshot_active_signature — множества (offer_id, share).
# Если при Push они не совпадают → в Keitaro кто-то менял поток → конфликт 409.

def _keitaro_active_signature(offers: list[dict]) -> set[tuple[int, int]]:
    sig: set[tuple[int, int]] = set()
    for item in offers:
        offer_id = item.get("offer_id")
        if offer_id is None:
            continue
        state = item.get("state", "active")
        if state and state != "active":
            continue
        sig.add((int(offer_id), int(item.get("share", 0))))
    return sig


def _snapshot_active_signature(snapshot_json: str) -> set[tuple[int, int]]:
    sig: set[tuple[int, int]] = set()
    for item in json.loads(snapshot_json or "[]"):
        if item.get("status", "active") != "active":
            continue
        sig.add((int(item["offer_id"]), int(item.get("share", 0))))
    return sig


def _serialize_campaign(campaign: Campaign) -> dict:
    streams = []
    for stream in campaign.streams:
        streams.append(
            {
                "id": stream.id,
                "keitaro_id": stream.keitaro_id,
                "name": stream.name,
                "position": stream.position,
                "is_offer_stream": stream.is_offer_stream,
                "dirty": stream.dirty,
                "offers": [
                    {
                        "id": o.id,
                        "offer_id": o.offer_id,
                        "offer_name": o.offer_name,
                        "share": o.share,
                        "pinned": o.pinned,
                        "status": o.status,
                    }
                    for o in stream.offers
                ]
                if stream.is_offer_stream
                else [],
            }
        )
    return {
        "id": campaign.id,
        "keitaro_id": campaign.keitaro_id,
        "name": campaign.name,
        "alias": campaign.alias,
        "streams": streams,
    }


def _get_campaign(db: Session, keitaro_campaign_id: int) -> Campaign:
    campaign = db.scalar(
        select(Campaign)
        .where(Campaign.keitaro_id == keitaro_campaign_id)
        .options(
            selectinload(Campaign.streams).selectinload(Stream.offers),
        )
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Кампания ещё не загружена. Сначала Fetch streams.")
    return campaign


def _get_stream(db: Session, stream_id: int) -> Stream:
    stream = db.scalar(
        select(Stream)
        .where(Stream.id == stream_id)
        .options(selectinload(Stream.offers), selectinload(Stream.campaign))
    )
    if not stream:
        raise HTTPException(status_code=404, detail="Поток не найден")
    return stream


def _require_offer_stream(stream: Stream) -> None:
    if not stream.is_offer_stream:
        raise HTTPException(
            status_code=400,
            detail="Этот поток без офферов — редактировать нечего",
        )


async def _offer_name(client: KeitaroClient, offer_id: int) -> str:
    offers = await client.list_offers()
    for offer in offers:
        if offer.get("id") == offer_id:
            return str(offer.get("name") or offer_id)
    return str(offer_id)


async def fetch_streams(
    db: Session,
    client: KeitaroClient,
    keitaro_campaign_id: int,
) -> dict:
    """Забрать потоки из Keitaro в локальную БД."""
    existing = db.scalar(
        select(Campaign)
        .where(Campaign.keitaro_id == keitaro_campaign_id)
        .options(selectinload(Campaign.streams))
    )
    if existing and any(s.dirty for s in existing.streams):
        raise HTTPException(
            status_code=409,
            detail="Есть неопубликованный черновик. Сначала Push или Cancel.",
        )

    try:
        campaign_data = await client.get(f"/campaigns/{keitaro_campaign_id}")
        remote_streams = await client.get_campaign_streams(keitaro_campaign_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if existing:
        campaign = existing
        campaign.name = campaign_data.get("name") or campaign.name
        campaign.alias = campaign_data.get("alias") or campaign.alias
    else:
        campaign = Campaign(
            keitaro_id=keitaro_campaign_id,
            name=campaign_data.get("name") or "",
            alias=campaign_data.get("alias") or "",
        )
        db.add(campaign)
        db.flush()

    # словарь локальных потоков; 
    local_streams_by_keitaro_id = {s.keitaro_id: s for s in campaign.streams}

    # Имена офферов
    offer_name_name_by_id: dict[int, str] = {}
    try:
        for offer in await client.list_offers():
            offer_name_name_by_id[int(offer["id"])] = str(offer.get("name") or offer["id"])
    except Exception:
        offer_name_name_by_id = {}

    # какие id пришли из Keitaro
    remote_streams_seen_ids: set[int] = set() 
    for remote_stream in remote_streams:
        kid = int(remote_stream["id"])
        remote_streams_seen_ids.add(kid)
        schema = remote_stream.get("schema") or ""
        remote_offers = remote_stream.get("offers") or []
        is_offer_stream = bool(remote_offers) or schema in ("landings", "offers") # проверяем, является ли поток офферным, где мы редактируем офферы

        stream = local_streams_by_keitaro_id.get(kid)
        if not stream:
            stream = Stream(campaign_id=campaign.id, keitaro_id=kid)
            db.add(stream)
            campaign.streams.append(stream)

        stream.name = remote_stream.get("name") or f"Stream {kid}"
        stream.position = int(remote_stream.get("position") or 0)
        stream.is_offer_stream = is_offer_stream
        stream.dirty = False

        if not is_offer_stream:
            stream.offers.clear()
            stream.published_snapshot = "[]"
            continue

        remote_by_offer = {
            int(item["offer_id"]): item
            for item in remote_offers
            if item.get("offer_id") is not None
        }
        local_by_offer = {o.offer_id: o for o in stream.offers}

        # Обновить/добавить то, что есть в Keitaro
        for offer_id, item in remote_by_offer.items():
            local = local_by_offer.get(offer_id)
            if not local:
                local = StreamOffer(offer_id=offer_id, stream=stream)
                stream.offers.append(local)
            local.offer_name = offer_name_name_by_id.get(offer_id, local.offer_name or str(offer_id))
            local.share = int(item.get("share") or 0)
            local.status = "active"
            # pinned — локальная мета; при первом появлении False

        # Были у нас, пропали в Keitaro → removed (серые)
        for offer_id, local in local_by_offer.items():
            if offer_id not in remote_by_offer:
                local.status = "removed"
                local.share = 0

        stream.published_snapshot = _snapshot_offers(list(stream.offers))

    # Удалить локальные потоки, которых больше нет в Keitaro
    for stream in list(campaign.streams):
        if stream.keitaro_id not in remote_streams_seen_ids:
            db.delete(stream)

    db.commit()
    db.refresh(campaign)
    return get_local_campaign(db, keitaro_campaign_id)


def get_local_campaign(db: Session, keitaro_campaign_id: int) -> dict:
    return _serialize_campaign(_get_campaign(db, keitaro_campaign_id))


async def add_offer(
    db: Session,
    client: KeitaroClient,
    stream_id: int,
    offer_id: int,
) -> dict:
    stream = _get_stream(db, stream_id)
    _require_offer_stream(stream)

    if any(o.offer_id == offer_id and o.status == "active" for o in stream.offers):
        raise HTTPException(status_code=400, detail="Оффер уже есть в потоке")

    existing = next((o for o in stream.offers if o.offer_id == offer_id), None)
    name = await _offer_name(client, offer_id)
    if existing:
        existing.status = "active"
        existing.offer_name = name or existing.offer_name
        existing.pinned = False
    else:
        stream.offers.append(
            StreamOffer(
                offer_id=offer_id,
                offer_name=name,
                share=0,
                pinned=False,
                status="active",
            )
        )

    redistribute(list(stream.offers))
    stream.dirty = True
    db.commit()
    return _serialize_campaign(_get_campaign(db, stream.campaign.keitaro_id))


def remove_offer(db: Session, stream_id: int, offer_id: int) -> dict:
    stream = _get_stream(db, stream_id)
    _require_offer_stream(stream)

    offer = next((o for o in stream.offers if o.offer_id == offer_id), None)
    if not offer:
        raise HTTPException(status_code=404, detail="Оффер не найден в потоке")
    if offer.status == "removed":
        raise HTTPException(status_code=400, detail="Оффер уже удалён")

    active_count = sum(1 for o in stream.offers if o.status == "active")
    if active_count <= 1:
        raise HTTPException(status_code=400, detail="Нельзя удалить последний активный оффер")

    offer.status = "removed"
    offer.share = 0
    offer.pinned = False
    redistribute(list(stream.offers))
    stream.dirty = True
    db.commit()
    return _serialize_campaign(_get_campaign(db, stream.campaign.keitaro_id))


def bring_back_offer(db: Session, stream_id: int, offer_id: int) -> dict:
    stream = _get_stream(db, stream_id)
    _require_offer_stream(stream)

    offer = next((o for o in stream.offers if o.offer_id == offer_id), None)
    if not offer:
        raise HTTPException(status_code=404, detail="Оффер не найден в потоке")
    if offer.status != "removed":
        raise HTTPException(status_code=400, detail="Оффер и так активен")

    offer.status = "active"
    offer.pinned = False
    redistribute(list(stream.offers))
    stream.dirty = True
    db.commit()
    return _serialize_campaign(_get_campaign(db, stream.campaign.keitaro_id))


def toggle_pin(db: Session, stream_id: int, offer_id: int, pinned: bool) -> dict:
    stream = _get_stream(db, stream_id)
    _require_offer_stream(stream)

    offer = next((o for o in stream.offers if o.offer_id == offer_id), None)
    if not offer:
        raise HTTPException(status_code=404, detail="Оффер не найден в потоке")
    if offer.status != "active":
        raise HTTPException(status_code=400, detail="Пинить можно только активный оффер")

    offer.pinned = pinned
    # Pin сам по себе не меняет доли и не требует Push (как в видео)
    db.commit()
    return _serialize_campaign(_get_campaign(db, stream.campaign.keitaro_id))


async def push_stream(db: Session, client: KeitaroClient, stream_id: int) -> dict:
    stream = _get_stream(db, stream_id)
    _require_offer_stream(stream)
    if not stream.dirty:
        raise HTTPException(status_code=400, detail="Нет изменений для публикации")

    try:
        remote = await client.get(f"/streams/{stream.keitaro_id}")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    remote_sig = _keitaro_active_signature(remote.get("offers") or [])
    local_published_sig = _snapshot_active_signature(stream.published_snapshot)
    if remote_sig != local_published_sig:
        raise HTTPException(
            status_code=409,
            detail=(
                "Конфликт: в Keitaro поток изменился с момента последней синхронизации. "
                "Сделайте Cancel, затем Fetch streams, и повторите правки."
            ),
        )

    payload = {
        "offers": _offer_payload_for_keitaro(list(stream.offers)),
    }
    try:
        await client.put(f"/streams/{stream.keitaro_id}", payload)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    stream.published_snapshot = _snapshot_offers(list(stream.offers))
    stream.dirty = False
    db.commit()
    return _serialize_campaign(_get_campaign(db, stream.campaign.keitaro_id))


def cancel_stream(db: Session, stream_id: int) -> dict:
    stream = _get_stream(db, stream_id)
    _require_offer_stream(stream)
    if not stream.dirty:
        raise HTTPException(status_code=400, detail="Черновика нет — отменять нечего")

    _apply_snapshot(stream, stream.published_snapshot)
    stream.dirty = False
    db.commit()
    return _serialize_campaign(_get_campaign(db, stream.campaign.keitaro_id))
