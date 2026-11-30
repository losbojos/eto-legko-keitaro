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
        # Ключ передаётся заголовком Api-Key (так требует Keitaro)
        self.headers = {"Api-Key": settings.keitaro_api_key}

    async def get(self, path: str, params: dict | None = None):
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{self.base_url}{path}",
                headers=self.headers,
                params=params,
            )
            response.raise_for_status()
            return response.json()

    async def list_offers(self):
        return await self.get("/offers")


# Один экземпляр на всё приложение — настройки читаются при импорте
keitaro = KeitaroClient()
