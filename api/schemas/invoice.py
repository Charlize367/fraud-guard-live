from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InvoiceEvaluationRequest(BaseModel):
    """Reviewer-confirmed invoice details submitted for fraud evaluation."""

    model_config = ConfigDict(extra="forbid")

    company_id: int = Field(gt=0)
    invoice_id: int = Field(gt=0)
    vendor_id: int = Field(gt=0)

    invoice_number: str = Field(min_length=1, max_length=100)
    supplier_name: str = Field(min_length=1, max_length=255)

    invoice_date: date | None = None
    due_date: date | None = None

    purchase_order_number: str | None = Field(
        default=None,
        max_length=100,
    )

    subtotal: Decimal | None = Field(default=None, ge=0)
    tax_amount: Decimal | None = Field(default=None, ge=0)

    invoice_amount: Decimal = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)

    @field_validator("invoice_number", "supplier_name")
    @classmethod
    def strip_required_strings(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("purchase_order_number")
    @classmethod
    def normalize_po_number(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class InvoiceEvaluationResponse(BaseModel):
    """Invoice fraud evaluation result returned to the frontend."""

    model_config = ConfigDict(from_attributes=True)

    invoice_id: int
    risk_score: float
    risk_level: str | None = None
    flagged_reasons: list[str] = Field(default_factory=list)
    requires_human_review: bool = True
    predictions: dict | None = None
    explanation: str | None = None


class InvoiceSubmissionRequest(BaseModel):
    """Reviewer-confirmed details for creating and evaluating a new invoice."""

    model_config = ConfigDict(extra="forbid")

    company_id: int = Field(gt=0)
    vendor_id: int = Field(gt=0)
    purchase_order_id: int | None = None

    invoice_number: str = Field(min_length=1, max_length=100)
    supplier_name: str = Field(min_length=1, max_length=255)
    invoice_date: date
    due_date: date | None = None
    subtotal: Decimal | None = Field(default=None, ge=0)
    tax_amount: Decimal | None = Field(default=None, ge=0)
    invoice_amount: Decimal = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)

    @field_validator("invoice_number", "supplier_name")
    @classmethod
    def strip_required_strings(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.strip().upper()


class CompanyOption(BaseModel):
    company_id: int
    company_name: str


class VendorOption(BaseModel):
    vendor_id: int
    vendor_name: str


class AnalysisHistoryRecord(BaseModel):
    """Saved invoice risk assessment displayed in analysis history."""

    model_config = ConfigDict(from_attributes=True)

    risk_assessment_id: int
    invoice_id: int
    invoice_number: str
    supplier_name: str
    risk_score: float
    risk_level: str
    assessment_status: str
    assessed_at: datetime
