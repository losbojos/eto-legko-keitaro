"""Создание кампании в Keitaro по ТЗ: 2 потока + domain/group/source."""

from __future__ import annotations

import re
import uuid

from app.keitaro import KeitaroClient
from app.schemas import CreateCampaignRequest, CreateCampaignResponse

GOOGLE_URL = "https://www.google.com"


def _pick_first(items: list[dict], label: str) -> dict:
    if not items:
        raise RuntimeError(f"В Keitaro нет доступных {label}")
    return items[0]


def _make_alias(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    slug = (slug or "campaign")[:40]
    return f"{slug}-{uuid.uuid4().hex[:8]}"


async def create_campaign_with_streams(
    client: KeitaroClient,
    data: CreateCampaignRequest,
) -> CreateCampaignResponse:
    domain = _pick_first(await client.list_domains(), "доменов")
    group = _pick_first(await client.list_campaign_groups(), "групп кампаний")
    source = _pick_first(await client.list_traffic_sources(), "источников трафика")

    campaign = await client.create_campaign(
        {
            "name": data.name,
            "alias": _make_alias(data.name),
            "type": "position",
            "domain_id": domain["id"],
            "group_id": group["id"],
            "traffic_source_id": source["id"],
        }
    )
    campaign_id = campaign["id"]

    # Поток 1: фильтр по стране → редирект на Google
    geo_stream = await client.create_stream(
        {
            "campaign_id": campaign_id,
            "name": f"Geo {data.geo} → Google",
            "type": "regular",
            "position": 1,
            "schema": "action",
            "action_type": "http",
            "action_payload": GOOGLE_URL,
            "collect_clicks": True,
            "filters": [
                {
                    "name": "country",
                    "mode": "accept",
                    "payload": data.geo_codes,
                }
            ],
        }
    )

    # Поток 2: все, кого не поймал первый → выбранный оффер
    offer_stream = await client.create_stream(
        {
            "campaign_id": campaign_id,
            "name": "Offers",
            "type": "regular",
            "position": 2,
            "schema": "landings",
            "action_type": "http",
            "collect_clicks": True,
            "offers": [{"offer_id": data.offer_id, "share": 100}],
        }
    )

    return CreateCampaignResponse(
        campaign_id=campaign_id,
        alias=campaign["alias"],
        name=campaign["name"],
        domain_id=domain["id"],
        group_id=group["id"],
        traffic_source_id=source["id"],
        geo_stream_id=geo_stream["id"],
        offer_stream_id=offer_stream["id"],
        offer_id=data.offer_id,
    )
