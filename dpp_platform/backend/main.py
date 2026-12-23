"""DPP Platform API entrypoint."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.src.core.config import CORS_ORIGINS
from backend.src.core.database import create_tables
from backend.src.data_definitions.router import router as data_definitions_router
from backend.src.extraction.router import router as extraction_router
from backend.src.loading.router import router as loading_router
from backend.src.transformation.router import router as transformation_router

app = FastAPI(title="DPP Platform API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.on_event("startup")
def on_startup() -> None:
    create_tables()


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


app.include_router(data_definitions_router)
app.include_router(extraction_router)
app.include_router(transformation_router)
app.include_router(loading_router)
