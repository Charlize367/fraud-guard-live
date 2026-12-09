
from fastapi import APIRouter, File, HTTPException, UploadFile
import pymupdf

from api.services.pdf_extraction import (
    extract_pdf_text,
    extract_invoice_fields,
)

router = APIRouter(prefix="/api/invoices", tags=["PDF Extraction"])


@router.post("/extract")
async def extract_invoice_pdf(file: UploadFile = File(...)):

    pdf_bytes = await file.read()

    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Empty PDF.")

    try:
        # 1. Extract raw text from the PDF.
        raw_text = extract_pdf_text(pdf_bytes)

        if not raw_text.strip():
            raise HTTPException(
                status_code=422,
                detail="No extractable text found."
            )

        # 2. Extract structured invoice fields.
        invoice_fields = extract_invoice_fields(raw_text)

        # 3. Return structured information.
        return {
            "filename": file.filename,
            "extracted_fields": invoice_fields,
        }

    except HTTPException:
        raise
    except (pymupdf.FileDataError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="Invalid or corrupted PDF."
        )
    finally:
        await file.close()
