import httpx

from app.config import settings


class KeitaroClient:
    """Тонкая обёртка над Keitaro Admin API v1."""

    def __init__(self) -> None:
        # В .env может быть и https://host, и https://host/admin_api/v1 —
        # нормализуем, чтобы путь не удвоился.
        root = settings.keitaro_url.rstrip("/")
        suffix = "/admin_api/v1"
        if root.endswith(suffix):
            self.base_url = root
        else:
            self.base_url = root + suffix
        self.headers = {
            "Api-Key": settings.keitaro_api_key,
            "Content-Type": "application/json",
        }

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        json: dict | None = None,
    ):
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.request(
                method,
                f"{self.base_url}{path}",
                headers=self.headers,
                params=params,
                json=json,
            )
            response.raise_for_status()
            if response.status_code == 204 or not response.content:
                return None
            return response.json()

    async def get(self, path: str, params: dict | None = None):
        return await self._request("GET", path, params=params)

    async def post(self, path: str, json: dict):
        return await self._request("POST", path, json=json)

    async def put(self, path: str, json: dict):
        return await self._request("PUT", path, json=json)

    async def list_offers(self):
        return await self.get("/offers")

    async def list_domains(self):
        return await self.get("/domains")

    async def list_campaign_groups(self):
        return await self.get("/groups", params={"type": "campaigns"})

    async def list_traffic_sources(self):
        return await self.get("/traffic_sources")

    async def create_campaign(self, payload: dict):
        return await self.post("/campaigns", payload)

    async def create_stream(self, payload: dict):
        return await self.post("/streams", payload)

    async def get_campaign_streams(self, campaign_id: int):
        return await self.get(f"/campaigns/{campaign_id}/streams")


keitaro = KeitaroClient()
