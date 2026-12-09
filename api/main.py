from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title="Fraud Guard Live API",
    description="Invoice fraud detection and risk evaluation service",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "Fraud Guard Live API"
    }


try:
    from api.routes.invoices import router as invoices_router
    from api.routes.pdf import router as pdf_extraction_router
except ImportError:
    from routes.invoices import router as invoices_router
    from routes.pdf import router as pdf_extraction_router


app.include_router(invoices_router)
app.include_router(pdf_extraction_router)