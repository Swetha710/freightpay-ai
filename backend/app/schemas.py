from decimal import Decimal, InvalidOperation
from typing import Literal
from pydantic import BaseModel, Field, field_validator

Category = Literal[
    "BASE_FREIGHT",
    "FUEL_SURCHARGE",
    "DETENTION",
    "WAREHOUSING",
    "MAINTENANCE",
    "CUSTOMS",
    "OTHER",
    "UNKNOWN",
]


class Line(BaseModel):
    description: str
    category: Category
    quantity: str | None
    unit_price: str | None
    amount: str | None
    source_page: int = Field(ge=1, le=3)
    source_text: str | None

    @field_validator("quantity", "unit_price", "amount")
    @classmethod
    def valid_decimal(cls, value):
        try:
            if value is not None and not Decimal(value).is_finite():
                raise ValueError("A finite decimal string is required")
        except InvalidOperation as error:
            raise ValueError("A finite decimal string is required") from error
        return value


class SourceEvidence(BaseModel):
    vendor_name: str | None
    invoice_number: str | None
    po_number: str | None
    total: str | None
    invoice_date: str | None


class Extraction(BaseModel):
    vendor_name: str | None
    vendor_address: str | None
    invoice_number: str | None
    invoice_date: str | None
    due_date: str | None
    po_number: str | None
    currency: str | None
    shipment_reference: str | None
    invoice_type: Literal["FINAL", "PARTIAL", "CREDIT", "UNKNOWN"]
    lines: list[Line]
    subtotal: str | None
    tax: str | None
    total: str | None
    payment_terms: str | None
    evidence: SourceEvidence
    warnings: list[str]

    @field_validator("subtotal", "tax", "total")
    @classmethod
    def valid_decimal(cls, value):
        try:
            if value is not None and not Decimal(value).is_finite():
                raise ValueError("A finite decimal string is required")
        except InvalidOperation as error:
            raise ValueError("A finite decimal string is required") from error
        return value


class Correction(BaseModel):
    values: dict[str, str | None | list[dict]]
    reason: str = Field(min_length=3, max_length=2000)


class Action(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class ReviewAction(Action):
    status: Literal["AWAITING_SUPPLIER", "AWAITING_PROCUREMENT"]


class POConfirmation(Action):
    po_id: str


class PolicyUpdate(BaseModel):
    percentage: Decimal = Field(ge=0, le=100)
    absolute_minor: int = Field(ge=0, le=10000000)
    arithmetic_minor: int = Field(ge=0, le=100)


class ResetRequest(BaseModel):
    confirmation: Literal["RESET SYNTHETIC DATA"]


class SubmissionResponse(BaseModel):
    invoice_id: str
    run_id: str
    document_id: str | None = None
    disposition: Literal["NEW_SUBMISSION", "RETRY_EXISTING", "LINKED_EXISTING"] = (
        "NEW_SUBMISSION"
    )


class HealthResponse(BaseModel):
    status: str
    ai_configured: bool
    model: str
    protected: bool
    demo_reset_enabled: bool


class PolicyResponse(BaseModel):
    version: int
    percentage: str
    absolute_minor: int
    arithmetic_minor: int
    created_at: str


class EventResponse(BaseModel):
    id: str
    run_id: str
    stage: str
    status: str
    summary: str
    evidence: dict
    started_at: str
    completed_at: str | None
    duration_ms: int | None


class RunResponse(BaseModel):
    id: str
    invoice_id: str
    document_id: str | None
    status: str
    stage: str
    decision: str | None
    error: str | None
    policy_version: int
    result: dict | None
    extraction_metadata: dict | None
    started_at: str
    completed_at: str | None
    duration_ms: int | None
    events: list[EventResponse] = []


class RunsResponse(BaseModel):
    items: list[RunResponse]
    total: int


class DraftUpdate(BaseModel):
    values: dict[str, str | None | list[dict]] = Field(default_factory=dict)
    note: str = Field(default="", max_length=5000)
    revision: int = Field(ge=0)


class NonPOSubmission(BaseModel):
    confirmed_no_po: Literal[True]
    category: Literal["EMERGENCY_REPAIR", "ROADSIDE_MAINTENANCE", "TOWING"]
    justification: str = Field(min_length=20, max_length=5000)
    reference: str = Field(min_length=3, max_length=200)
    evidence_ids: list[str] = Field(min_length=1, max_length=10)


class ManagerAuthorization(Action):
    authorized_amount: Decimal = Field(gt=0, decimal_places=2, max_digits=14)


class BulkDocuments(BaseModel):
    invoice_ids: list[str] = Field(min_length=1, max_length=50)
