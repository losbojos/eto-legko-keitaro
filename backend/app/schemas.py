from pydantic import BaseModel, Field, field_validator


class CreateCampaignRequest(BaseModel):
    name: str = Field(min_length=1, description="Название кампании")
    geo: str = Field(
        min_length=2,
        description="Код страны ISO, например AU. Можно несколько: MX, AU",
    )
    offer_id: int = Field(gt=0, description="ID оффера в Keitaro")

    @field_validator("name", "geo")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("поле не должно быть пустым")
        return value

    @field_validator("geo")
    @classmethod
    def normalize_geo(cls, value: str) -> str:
        # "mx, au" -> "MX,AU" для единообразия
        parts = [p.strip().upper() for p in value.split(",") if p.strip()]
        if not parts:
            raise ValueError("укажите хотя бы один geo-код")
        for code in parts:
            if len(code) != 2 or not code.isalpha():
                raise ValueError(f"некорректный geo-код: {code}")
        return ",".join(parts)

    @property
    def geo_codes(self) -> list[str]:
        return self.geo.split(",")


class CreateCampaignResponse(BaseModel):
    campaign_id: int
    alias: str
    name: str
    domain_id: int
    group_id: int
    traffic_source_id: int
    geo_stream_id: int
    offer_stream_id: int
    offer_id: int


class AddOfferRequest(BaseModel):
    offer_id: int = Field(gt=0)


class PinOfferRequest(BaseModel):
    pinned: bool
