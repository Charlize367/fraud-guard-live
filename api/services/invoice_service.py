"""Service layer for tenant-scoped invoice evaluation."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
import math

from datetime import datetime
from psycopg2.extras import Json

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from ml.src.data.clean import clean_data
from ml.src.data.feature_engineering import create_invoice_features
from ml.src.models.predict import PredictionInputError, predict_all
from ml.src.models.registry import ModelRegistry, get_model_registry

try:
    from api.core.config import get_settings
    from api.schemas.invoice import (
        AnalysisHistoryRecord,
        InvoiceEvaluationRequest,
        InvoiceEvaluationResponse,
        InvoiceSubmissionRequest,
    )
except ImportError:
    from core.config import get_settings
    from schemas.invoice import (
        AnalysisHistoryRecord,
        InvoiceEvaluationRequest,
        InvoiceEvaluationResponse,
        InvoiceSubmissionRequest,
    )


FEATURE_TABLE_NAMES = (
    "invoices",
    "vendors",
    "employees",
    "purchase_orders",
    "expense_categories",
    "vendor_bank_accounts",
    "bank_accounts",
    "employee_authorization_history",
    "invoice_approval_history",
    "invoice_submission_history",
)


class InvoiceNotFoundError(LookupError):
    """Requested invoice does not exist in the requested company."""


class InvalidInvoiceDataError(ValueError):
    """Invoice or model input data is invalid for evaluation."""


class InvoicePredictionError(RuntimeError):
    """Model inference could not produce a usable result."""


class DuplicateInvoiceError(ValueError):
    """An invoice with the same tenant, vendor, and number already exists."""


class InvoiceSubmissionDataError(ValueError):
    """Submission references invalid tenant-owned records."""


@lru_cache(maxsize=1)
def _get_engine() -> Engine:
    database_url = get_settings().database_url.strip()

    if database_url.startswith("postgresql+psycopg://"):
        database_url = database_url.replace("postgresql+psycopg://", "postgresql+psycopg2://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg2://", 1)

    return create_engine(database_url)


def list_companies(engine: Engine | None = None) -> list[dict]:
    """Return companies available for invoice submission."""
    database = engine or _get_engine()
    with database.connect() as connection:
        rows = connection.execute(text("""
            SELECT company_id, company_name
            FROM companies
            ORDER BY company_name
        """)).mappings().all()
    return [dict(row) for row in rows]


def list_vendors(company_id: int, engine: Engine | None = None) -> list[dict]:
    """Return vendors owned by one company."""
    database = engine or _get_engine()
    with database.connect() as connection:
        rows = connection.execute(text("""
            SELECT vendor_id, vendor_name
            FROM vendors
            WHERE company_id = :company_id
            ORDER BY vendor_name
        """), {"company_id": company_id}).mappings().all()
    return [dict(row) for row in rows]


def _find_invoice(engine: Engine, request: InvoiceEvaluationRequest) -> dict:
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT company_id, invoice_id, vendor_id, invoice_amount
                FROM invoices
                WHERE company_id = :company_id
                  AND invoice_id = :invoice_id
            """),
            {"company_id": request.company_id, "invoice_id": request.invoice_id},
        ).mappings().first()

    if result is None:
        raise InvoiceNotFoundError(
            f"Invoice not found for company_id={request.company_id} "
            f"and invoice_id={request.invoice_id}"
        )

    invoice = dict(result)
    if int(invoice["vendor_id"]) != request.vendor_id:
        raise InvalidInvoiceDataError(
            "Request vendor_id does not match the invoice in PostgreSQL"
        )
    if Decimal(str(invoice["invoice_amount"])) != Decimal(str(request.invoice_amount)):
        raise InvalidInvoiceDataError(
            "Request invoice_amount does not match the invoice in PostgreSQL"
        )
    return invoice


def _load_feature_tables(engine: Engine, company_id: int) -> dict[str, pd.DataFrame]:
    """Load only tables used by feature engineering, scoped to the tenant."""
    cleaned_tables: dict[str, pd.DataFrame] = {}

    with engine.connect() as connection:
        for table_name in FEATURE_TABLE_NAMES:
            if table_name == "bank_accounts":
                frame = pd.read_sql(text('SELECT * FROM "bank_accounts"'), connection)
            else:
                frame = pd.read_sql(
                    text(f'SELECT * FROM "{table_name}" WHERE company_id = :company_id'),
                    connection,
                    params={"company_id": company_id},
                )
            cleaned_tables[table_name] = clean_data(table_name, frame)

    return cleaned_tables


def _first_output(outputs: dict, key: str):
    values = outputs.get(key)
    if not isinstance(values, list) or not values:
        raise InvoicePredictionError(f"Model output '{key}' is missing")
    return values[0]


def evaluate_invoice(
    request: InvoiceEvaluationRequest,
    *,
    engine: Engine | None = None,
    registry: ModelRegistry | None = None,
) -> InvoiceEvaluationResponse:
    """Evaluate one invoice using complete tenant history and separate model outputs."""
    database = engine or _get_engine()
    _find_invoice(database, request)

    cleaned_tables = _load_feature_tables(database, request.company_id)

    try:
        processed = create_invoice_features(cleaned_tables)
    except Exception as exc:
        raise InvalidInvoiceDataError(
            f"Could not prepare model-compatible invoice features: {exc}"
        ) from exc

    if not {"company_id", "invoice_id"}.issubset(processed.columns):
        raise InvalidInvoiceDataError(
            "Feature engineering output lost company_id or invoice_id"
        )

    matches = processed[
        (processed["company_id"] == request.company_id)
        & (processed["invoice_id"] == request.invoice_id)
    ].copy()
    if matches.empty:
        raise InvalidInvoiceDataError(
            "The invoice exists but has no usable submission feature row"
        )

    if "submission_number" in matches.columns:
        matches = matches.sort_values(
            ["submission_number", "submitted_at"]
            if "submitted_at" in matches.columns
            else ["submission_number"],
            na_position="last",
        )
    elif "submitted_at" in matches.columns:
        matches = matches.sort_values("submitted_at", na_position="last")

    target_features = matches.iloc[[0]].copy()

    model_registry = registry or get_model_registry()
    try:
        outputs = predict_all(target_features, model_registry)
    except PredictionInputError as exc:
        raise InvalidInvoiceDataError(str(exc)) from exc
    except Exception as exc:
        raise InvoicePredictionError(f"Model inference failed: {exc}") from exc

    kmeans = outputs["kmeans"]
    logistic = outputs["logistic_regression"]
    decision_tree = outputs["decision_tree"]

    probability = _first_output(logistic, "fraud_probability")
    if probability is None:
        raise InvoicePredictionError(
            "Logistic regression did not produce a fraud probability"
        )

    try:
        risk_score = float(probability)
    except (TypeError, ValueError) as exc:
        raise InvoicePredictionError(
            "Logistic regression fraud probability is not numeric"
        ) from exc

    if not math.isfinite(risk_score) or not 0.0 <= risk_score <= 1.0:
        raise InvoicePredictionError(
            "Logistic regression fraud probability must be between 0 and 1"
        )

    reasons: list[str] = []

    if _first_output(kmeans, "is_anomaly"):
        cluster = _first_output(kmeans, "cluster")
        distance = _first_output(kmeans, "anomaly_distance")
        threshold = _first_output(kmeans, "anomaly_threshold")
        reasons.append(
            "K-Means: anomaly distance exceeded the cluster threshold "
            f"(cluster={cluster}, distance={distance:.6f}, threshold={threshold:.6f})"
        )

    if _first_output(logistic, "predicted_class") == 1:
        reasons.append(
            "Logistic regression: predicted fraud "
            f"(probability={risk_score:.6f})"
        )

    decision_probability = _first_output(decision_tree, "fraud_probability")
    if _first_output(decision_tree, "predicted_class") == 1:
        probability_text = (
            f"probability={float(decision_probability):.6f}"
            if decision_probability is not None
            else "probability unavailable"
        )
        reasons.append(f"Decision Tree: predicted fraud ({probability_text})")

    # No approved risk bands exist. Leave risk_level unset so the existing
    # InvoiceEvaluationResponse default is preserved without inventing a band.
    evaluation_response = InvoiceEvaluationResponse(
        invoice_id=request.invoice_id,
        risk_score=risk_score,
        flagged_reasons=reasons,
        requires_human_review=True,
        predictions={
            "kmeans": kmeans,
            "logistic_regression": logistic,
            "decision_tree": decision_tree,
        },
    )

    kmeans_severity = ""
    if kmeans["anomaly_distance"] < kmeans["anomaly_threshold"]:
        kmeans_severity = "LOW"
    else:
        kmeans_severity = "HIGH"


    def analyze_severity(result):
        probability = result["fraud_probability"][0]

        if probability < 0.30:
            return "LOW"
        elif probability < 0.70:
            return "MEDIUM"
        else:
            return "HIGH"

    logistic_severity = analyze_severity(logistic)
    decision_severity = analyze_severity(decision_tree)

    risk_level = logistic_severity
        
    data_invoice_assessment = {
        "invoice_id" : evaluation_response.invoice_id,
        "assessment_version" : 1,
        "risk_score" : evaluation_response.risk_score,
        "risk_level" : risk_level,
        "model_version" : "v1.0",
        "ruleset_version" : "v1.0",
        "assessment_status" : "COMPLETED",
        "explanation" : evaluation_response.flagged_reasons,
        "assessed_at" : datetime.now()
    }
    
    data_kmeans_results = {
        "detection_type" : "ANOMALY",
        "detection_name" : "K-means",
        "detection_source" : "ML",
        "severity" : kmeans_severity,
        "finding_score": float(kmeans["anomaly_distance"][0]),
        "evidence": Json(kmeans),
        "created_at" : datetime.now()
    }

    data_logistic_results = {
        "detection_type" : "CLASSIFICATION",
        "detection_name" : "Logistic Regression",
        "detection_source" : "ML",
        "severity" : logistic_severity,
        "finding_score": float(logistic["fraud_probability"][0]),
        "evidence": Json(logistic),
        "created_at" : datetime.now()
    }

    data_decision_results = {
        "detection_type" : "DECISION_TREE",
        "detection_name" : "Decision Trees",
        "detection_source" : "ML",
        "severity" : decision_severity,
        "finding_score": float(decision_tree["fraud_probability"][0]),
        "evidence": Json(decision_tree),
        "created_at" : datetime.now()
    }

    invoice_risk_assessment_query = text("""
        INSERT INTO invoice_risk_assessments (invoice_id, assessment_version, risk_score, risk_level, model_version, ruleset_version,
        assessment_status, explanation, assessed_at)
        VALUES(:invoice_id, :assessment_version, :risk_score, :risk_level, :model_version, :ruleset_version,
        :assessment_status, :explanation, :assessed_at)
        RETURNING risk_assessment_id
    """)

    invoice_detection_results_query = text("""
        INSERT INTO invoice_detection_results (risk_assessment_id, detection_type, detection_name, detection_source, 
        severity, finding_score, evidence, created_at)
        VALUES(:risk_assessment_id, :detection_type, :detection_name, :detection_source, 
        :severity, :finding_score, :evidence, :created_at)
    """)

    with engine.connect() as conn:
        result = conn.execute(invoice_risk_assessment_query, data_invoice_assessment)

        risk_assessment_id = result.scalar_one()
        data_kmeans_results["risk_assessment_id"] = risk_assessment_id
        data_logistic_results["risk_assessment_id"] = risk_assessment_id
        data_decision_results["risk_assessment_id"] = risk_assessment_id

        conn.execute(invoice_detection_results_query, data_kmeans_results)
        conn.execute(invoice_detection_results_query, data_logistic_results)
        conn.execute(invoice_detection_results_query, data_decision_results)
        conn.commit()

    return evaluation_response


def submit_and_evaluate_invoice(
    request: InvoiceSubmissionRequest,
    *,
    engine: Engine | None = None,
    registry: ModelRegistry | None = None,
) -> InvoiceEvaluationResponse:
    """Create a new invoice and its initial submission, then run existing ML evaluation."""
    database = engine or _get_engine()

    with database.begin() as connection:
        company = connection.execute(
            text("SELECT company_id FROM companies WHERE company_id = :company_id"),
            {"company_id": request.company_id},
        ).first()
        if company is None:
            raise InvoiceSubmissionDataError(
                f"Company {request.company_id} does not exist"
            )

        vendor = connection.execute(
            text("""
                SELECT vendor_id
                FROM vendors
                WHERE company_id = :company_id
                  AND vendor_id = :vendor_id
            """),
            {
                "company_id": request.company_id,
                "vendor_id": request.vendor_id,
            },
        ).first()
        if vendor is None:
            raise InvoiceSubmissionDataError(
                "Vendor does not belong to the selected company"
            )

        if request.purchase_order_id is not None:
            purchase_order = connection.execute(
                text("""
                    SELECT purchase_order_id
                    FROM purchase_orders
                    WHERE company_id = :company_id
                      AND purchase_order_id = :purchase_order_id
                """),
                {
                    "company_id": request.company_id,
                    "purchase_order_id": request.purchase_order_id,
                },
            ).first()
            if purchase_order is None:
                raise InvoiceSubmissionDataError(
                    "Purchase order does not belong to the selected company"
                )

        existing = connection.execute(
            text("""
                SELECT invoice_id
                FROM invoices
                WHERE company_id = :company_id
                  AND vendor_id = :vendor_id
                  AND vendor_invoice_number = :invoice_number
                LIMIT 1
            """),
            {
                "company_id": request.company_id,
                "vendor_id": request.vendor_id,
                "invoice_number": request.invoice_number,
            },
        ).first()
        if existing is not None:
            raise DuplicateInvoiceError(
                "This invoice number already exists for the selected company and vendor"
            )

        inserted = connection.execute(
            text("""
                INSERT INTO invoices (
                    company_id,
                    vendor_id,
                    vendor_invoice_number,
                    vendor_name_snapshot,
                    invoice_amount,
                    currency,
                    invoice_date,
                    submission_timestamp,
                    purchase_order_id,
                    status
                )
                VALUES (
                    :company_id,
                    :vendor_id,
                    :invoice_number,
                    :supplier_name,
                    :invoice_amount,
                    :currency,
                    :invoice_date,
                    CURRENT_TIMESTAMP,
                    :purchase_order_id,
                    'PENDING'
                )
                RETURNING invoice_id
            """),
            {
                "company_id": request.company_id,
                "vendor_id": request.vendor_id,
                "invoice_number": request.invoice_number,
                "supplier_name": request.supplier_name,
                "invoice_amount": request.invoice_amount,
                "currency": request.currency,
                "invoice_date": request.invoice_date,
                "purchase_order_id": request.purchase_order_id,
            },
        ).mappings().one()
        generated_invoice_id = int(inserted["invoice_id"])

        connection.execute(
            text("""
                INSERT INTO invoice_submission_history (
                    company_id,
                    invoice_id,
                    submission_number,
                    submitted_at,
                    submitted_by_employee_id,
                    submission_status,
                    rejection_reason
                )
                VALUES (
                    :company_id,
                    :invoice_id,
                    1,
                    CURRENT_TIMESTAMP,
                    NULL,
                    'SUBMITTED',
                    NULL
                )
            """),
            {
                "company_id": request.company_id,
                "invoice_id": generated_invoice_id,
            },
        )

    evaluation_request = InvoiceEvaluationRequest(
        company_id=request.company_id,
        invoice_id=generated_invoice_id,
        vendor_id=request.vendor_id,
        invoice_number=request.invoice_number,
        supplier_name=request.supplier_name,
        invoice_date=request.invoice_date,
        due_date=request.due_date,
        subtotal=request.subtotal,
        tax_amount=request.tax_amount,
        invoice_amount=request.invoice_amount,
        currency=request.currency,
    )
    return evaluate_invoice(
        evaluation_request,
        engine=database,
        registry=registry,
    )


def list_analysis_history(engine: Engine | None = None) -> list[AnalysisHistoryRecord]:
    """Retrieve saved invoice risk assessments newest first."""
    database = engine or _get_engine()
    with database.connect() as connection:
        rows = connection.execute(text("""
            SELECT
                ira.risk_assessment_id,
                ira.invoice_id,
                i.vendor_invoice_number AS invoice_number,
                i.vendor_name_snapshot AS supplier_name,
                ira.risk_score,
                ira.risk_level,
                ira.assessment_status,
                ira.assessed_at
            FROM invoice_risk_assessments AS ira
            JOIN invoices AS i
              ON i.invoice_id = ira.invoice_id
            ORDER BY ira.assessed_at DESC
        """)).mappings().all()

    return [AnalysisHistoryRecord.model_validate(dict(row)) for row in rows]
