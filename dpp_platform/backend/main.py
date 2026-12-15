"""DPP platform API."""

import os
from datetime import datetime
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.engine import URL


PLATFORM_DIR = Path(__file__).resolve().parents[1]
load_dotenv(PLATFORM_DIR / ".env")


def make_database_url() -> URL:
    """Build a PostgreSQL URL without exposing special characters in credentials."""
    return URL.create(
        drivername="postgresql+psycopg",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ["DB_HOST"],
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME", "postgres"),
        query={"sslmode": os.getenv("DB_SSLMODE", "require")},
    )


engine = create_engine(make_database_url(), pool_pre_ping=True, pool_recycle=1800)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


class DataDefinition(Base):
    __tablename__ = "data_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    definition_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    data_source_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    data_format: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class DataDefinitionFile(Base):
    __tablename__ = "data_definition_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    definition_id: Mapped[int] = mapped_column(ForeignKey("data_definitions.id"), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(200), nullable=True)
    file_content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


DataSourceType = Literal["flat_files", "rdbms", "no_sql_db", "graph_db", "datalake"]
FlatFileFormat = Literal["csv", "json", "xml", "parquet"]


class DataDefinitionCreate(BaseModel):
    definition_name: str = Field(min_length=1, max_length=200)
    data_source_type: DataSourceType
    data_format: FlatFileFormat | None = None

    @field_validator("definition_name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Definition name cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_format(self):
        if self.data_source_type == "flat_files" and self.data_format is None:
            raise ValueError("Select a file format for flat_files")
        if self.data_source_type != "flat_files":
            self.data_format = None
        return self


class DataDefinitionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    definition_name: str
    data_source_type: str
    data_format: str | None
    created_at: datetime


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


app = FastAPI(title="DPP Platform API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "DPP_API_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.on_event("startup")
def create_tables() -> None:
    """Create the DPP-owned table when the API starts."""
    try:
        Base.metadata.create_all(bind=engine)
    except Exception as exc:
        raise RuntimeError(
            "Could not connect to PostgreSQL or create the data_definitions table. "
            "Check DB settings and the RDS network/security-group access."
        ) from exc


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


@app.get("/api/data-definitions", response_model=list[DataDefinitionRead])
def list_data_definitions(db: Session = Depends(get_db)):
    statement = select(DataDefinition).order_by(DataDefinition.created_at.desc(), DataDefinition.id.desc())
    return db.scalars(statement).all()


@app.post(
    "/api/data-definitions",
    response_model=DataDefinitionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_data_definition(payload: DataDefinitionCreate, db: Session = Depends(get_db)):
    definition = DataDefinition(
        definition_name=payload.definition_name,
        data_source_type=payload.data_source_type,
        data_format=payload.data_format,
    )
    try:
        db.add(definition)
        db.commit()
        db.refresh(definition)
        return definition
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not save the data definition to PostgreSQL.",
        ) from exc


@app.put("/api/data-definitions/{definition_id}", response_model=DataDefinitionRead)
def update_data_definition(
    definition_id: int,
    payload: DataDefinitionCreate,
    db: Session = Depends(get_db),
):
    definition = db.get(DataDefinition, definition_id)
    if definition is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data definition not found.")
    definition.definition_name = payload.definition_name
    definition.data_source_type = payload.data_source_type
    definition.data_format = payload.data_format
    try:
        db.commit()
        db.refresh(definition)
        return definition
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not update the data definition in PostgreSQL.",
        ) from exc


@app.post("/api/data-definitions/{definition_id}/files", status_code=status.HTTP_201_CREATED)
async def upload_data_definition_file(
    definition_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    definition = db.get(DataDefinition, definition_id)
    if definition is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data definition not found.")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose a non-empty file to upload.")
    existing_file = db.scalar(
        select(DataDefinitionFile).where(DataDefinitionFile.definition_id == definition_id)
    )
    file_name = existing_file.file_name if existing_file else Path(file.filename or "upload").name
    upload_dir = PLATFORM_DIR.parent / "flat_files"
    destination = upload_dir / f"{definition_id}_{file_name}"
    try:
        upload_dir.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        if existing_file:
            existing_file.content_type = file.content_type
            existing_file.file_content = content
        else:
            db.add(DataDefinitionFile(
                definition_id=definition_id,
                file_name=file_name,
                content_type=file.content_type,
                file_content=content,
            ))
        db.commit()
        return {"definition_id": definition_id, "file_name": file_name, "file_path": str(destination)}
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not save the uploaded file to PostgreSQL.",
        ) from exc


@app.post("/api/data-definitions/with-file", response_model=DataDefinitionRead, status_code=status.HTTP_201_CREATED)
async def create_data_definition_with_file(
    definition_name: str = Form(..., min_length=1, max_length=200),
    data_source_type: DataSourceType = Form(...),
    data_format: FlatFileFormat | None = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    try:
        payload = DataDefinitionCreate(
            definition_name=definition_name,
            data_source_type=data_source_type,
            data_format=data_format,
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose a non-empty file to upload.")
    definition = DataDefinition(
        definition_name=payload.definition_name,
        data_source_type=payload.data_source_type,
        data_format=payload.data_format,
    )
    upload_dir = PLATFORM_DIR.parent / "flat_files"
    file_name = Path(file.filename or "upload").name
    try:
        upload_dir.mkdir(parents=True, exist_ok=True)
        db.add(definition)
        db.flush()
        destination = upload_dir / f"{definition.id}_{file_name}"
        destination.write_bytes(content)
        db.add(DataDefinitionFile(
            definition_id=definition.id,
            file_name=file_name,
            content_type=file.content_type,
            file_content=content,
        ))
        db.commit()
        db.refresh(definition)
        return definition
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not save the data definition and uploaded file.",
        ) from exc
