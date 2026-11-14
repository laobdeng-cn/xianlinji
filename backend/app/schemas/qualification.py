"""Merchant qualification applications and platform review contracts."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EntityType = Literal["company", "sole_proprietor", "farmer"]
DocumentType = Literal["business_license", "agriculture_proof", "identity_proof"]
ApplicationStatus = Literal["draft", "submitted", "approved", "rejected"]


class ApplicationCreateIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    entity_type: EntityType
    legal_name: str = Field(min_length=2, max_length=150)
    registration_number: str | None = Field(default=None, max_length=40)
    contact_name: str = Field(min_length=2, max_length=80)
    contact_phone: str = Field(min_length=6, max_length=32, pattern=r"^[0-9+()\- ]+$")
    business_address: str = Field(min_length=5, max_length=255)

    @model_validator(mode="after")
    def registration_required(self):
        if self.entity_type != "farmer" and (not self.registration_number or len(self.registration_number) < 8):
            raise ValueError("企业或个体工商户必须填写有效的登记编号")
        return self


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    document_type: DocumentType
    original_filename: str
    mime_type: str
    size_bytes: int


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    merchant_id: uuid.UUID
    entity_type: EntityType
    legal_name: str
    registration_number: str | None
    contact_name: str
    contact_phone: str
    business_address: str
    status: ApplicationStatus
    submitted_at: datetime | None
    reviewed_at: datetime | None
    review_note: str | None
    documents: list[DocumentOut]


class QualificationStateOut(BaseModel):
    qualification_status: Literal["unverified", "pending", "approved", "rejected"]
    applications: list[ApplicationOut]


class ReviewDecisionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def reason_required(self):
        if self.decision == "rejected" and len(self.note) < 5:
            raise ValueError("驳回必须填写至少 5 个字符的审核原因")
        return self
