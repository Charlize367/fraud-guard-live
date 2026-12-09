try:
    from api.schemas.invoice import (
        AnalysisHistoryRecord,
        CompanyOption,
        InvoiceEvaluationRequest,
        InvoiceEvaluationResponse,
        InvoiceSubmissionRequest,
        VendorOption,
    )
except ImportError:
    from schemas.invoice import (
        AnalysisHistoryRecord,
        CompanyOption,
        InvoiceEvaluationRequest,
        InvoiceEvaluationResponse,
        InvoiceSubmissionRequest,
        VendorOption,
    )

try:
    from api.services.invoice_service import (
        DuplicateInvoiceError,
        InvalidInvoiceDataError,
        InvoiceNotFoundError,
        InvoicePredictionError,
        InvoiceSubmissionDataError,
        evaluate_invoice,
        list_analysis_history,
        submit_and_evaluate_invoice,
    )
except ImportError:
    from services.invoice_service import (
        DuplicateInvoiceError,
        InvalidInvoiceDataError,
        InvoiceNotFoundError,
        InvoicePredictionError,
        InvoiceSubmissionDataError,
        evaluate_invoice,
        list_analysis_history,
        submit_and_evaluate_invoice,
    )

from fastapi import APIRouter, HTTPException, status

from ml.src.utils.logging import get_logger

logger = get_logger("fraud_guard_live.api.invoices")

router = APIRouter(
    prefix="/invoices",
    tags=["invoices"],
    responses={404: {"description": "Not found"}},
)


@router.get("/companies", response_model=list[CompanyOption])
def list_company_options():
    logger.info("Loading company options")
    try:
        from api.services.invoice_service import list_companies

        companies = list_companies()
        logger.info("Loaded %d company options", len(companies))
        return companies
    except Exception as exc:
        logger.exception("Failed to load company options")
        raise HTTPException(status_code=503, detail=f"Could not load companies: {exc}") from exc


@router.get("/companies/{company_id}/vendors", response_model=list[VendorOption])
def list_vendor_options(company_id: int):
    logger.info("Loading vendor options for company_id=%d", company_id)
    try:
        from api.services.invoice_service import list_vendors

        vendors = list_vendors(company_id)
        logger.info("Loaded %d vendors for company_id=%d", len(vendors), company_id)
        return vendors
    except Exception as exc:
        logger.exception("Failed to load vendors for company_id=%d", company_id)
        raise HTTPException(status_code=503, detail=f"Could not load vendors: {exc}") from exc


@router.post(
    "/submit",
    response_model=InvoiceEvaluationResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_invoice_route(request: InvoiceSubmissionRequest) -> InvoiceEvaluationResponse:
    logger.info(
        "Invoice submission started: company_id=%d vendor_id=%d invoice_number=%s",
        request.company_id,
        request.vendor_id,
        request.invoice_number,
    )
    try:
        result = submit_and_evaluate_invoice(request)
        logger.info(
            "Invoice submission completed: company_id=%d invoice_id=%d vendor_id=%d",
            request.company_id,
            result.invoice_id,
            request.vendor_id,
        )
        return result
    except DuplicateInvoiceError as exc:
        logger.warning(
            "Duplicate invoice rejected: company_id=%d vendor_id=%d invoice_number=%s",
            request.company_id,
            request.vendor_id,
            request.invoice_number,
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InvoiceSubmissionDataError as exc:
        logger.warning("Invalid invoice submission: %s", exc)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except InvoiceNotFoundError as exc:
        logger.warning("Submitted invoice not found: %s", exc)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidInvoiceDataError as exc:
        logger.warning("Invalid invoice data: %s", exc)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except InvoicePredictionError as exc:
        logger.exception("Invoice prediction failed after submission")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.post(
    "/evaluate",
    response_model=InvoiceEvaluationResponse,
    status_code=status.HTTP_201_CREATED,
)
def evaluate_invoice_route(request: InvoiceEvaluationRequest) -> InvoiceEvaluationResponse:
    logger.info(
        "Existing invoice evaluation started: company_id=%d invoice_id=%d vendor_id=%d",
        request.company_id,
        request.invoice_id,
        request.vendor_id,
    )
    try:
        result = evaluate_invoice(request)
        logger.info(
            "Existing invoice evaluation completed: company_id=%d invoice_id=%d",
            request.company_id,
            result.invoice_id,
        )
        return result
    except InvoiceNotFoundError as exc:
        logger.warning("Invoice not found during evaluation: %s", exc)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidInvoiceDataError as exc:
        logger.warning("Invalid invoice evaluation data: %s", exc)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except InvoicePredictionError as exc:
        logger.exception("Invoice evaluation prediction failed")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.get("/analysis-history", response_model=list[AnalysisHistoryRecord])
def get_analysis_history():
    logger.info("Loading saved invoice analysis history")
    try:
        records = list_analysis_history()
        logger.info("Loaded %d saved invoice assessments", len(records))
        return records
    except Exception as exc:
        logger.exception("Failed to load invoice analysis history")
        raise HTTPException(status_code=503, detail="Could not load analysis history") from exc