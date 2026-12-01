from pydantic import BaseModel, Field


class AddOfferBody(BaseModel):
    offer_id: int = Field(gt=0)


class OpenCampaignBody(BaseModel):
    keitaro_campaign_id: int = Field(gt=0)


class CreateCampaignBody(BaseModel):
    name: str = Field(max_length=200)
    geo: str
    offer_id: int = Field(gt=0)
    domain_id: int | None = Field(default=None, gt=0)
    group_id: int | None = Field(default=None, gt=0)
    traffic_source_id: int | None = Field(default=None, gt=0)
    idempotency_key: str | None = None
