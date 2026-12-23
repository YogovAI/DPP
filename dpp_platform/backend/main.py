"""DPP platform API."""

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, JSON, LargeBinary, String, Text, create_engine, func, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.engine import URL

try:
    from backend.extraction_service import execute_extraction, execute_loading, preview_definition
except ImportError:
    from extraction_service import execute_extraction, execute_loading, preview_definition


BACKEND_DIR = Path(__file__).resolve().parent
PLATFORM_DIR = BACKEND_DIR.parent
load_dotenv(BACKEND_DIR / ".env")
load_dotenv(PLATFORM_DIR / ".env")

S3_FLAT_FILES_BUCKET = (
    os.getenv("S3_FLAT_FILES_BUCKET")
    or os.getenv("AWS_S3_BUCKET")
    or "dpp-flat-files"
).strip() or "dpp-flat-files"
S3_FLAT_FILES_PREFIX = os.getenv("S3_FLAT_FILES_PREFIX", "").strip("/")
AWS_REGION = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION")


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
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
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


class ExtractionJob(Base):
    __tablename__ = "extraction_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    definition_id: Mapped[int] = mapped_column(ForeignKey("data_definitions.id"), nullable=False, index=True)
    extraction_mode: Mapped[str] = mapped_column(String(30), nullable=False, default="full")
    watermark_column: Mapped[str | None] = mapped_column(String(120), nullable=True)
    compute_mode: Mapped[str] = mapped_column(String(40), nullable=False, default="auto")
    size_threshold_mb: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    staging_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    options: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExtractionRun(Base):
    __tablename__ = "extraction_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("extraction_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    detected_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    selected_engine: Mapped[str] = mapped_column(String(40), nullable=False)
    records_extracted: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TransformationTarget(Base):
    __tablename__ = "transformation_targets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source_definition_id: Mapped[int | None] = mapped_column(
        ForeignKey("data_definitions.id"), nullable=True, index=True
    )
    source_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    target_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(50), nullable=False)
    target_location: Mapped[str] = mapped_column(String(1024), nullable=False)
    target_format: Mapped[str | None] = mapped_column(String(30), nullable=True)
    business_requirement: Mapped[str | None] = mapped_column(Text, nullable=True)
    rules: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TransformationGraph(Base):
    __tablename__ = "transformation_graphs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    graph_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    source_definition_ids: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    target_ids: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    field_mappings: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class LoadingJob(Base):
    __tablename__ = "loading_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    source_definition_id: Mapped[int] = mapped_column(ForeignKey("data_definitions.id"), nullable=False, index=True)
    target_id: Mapped[int] = mapped_column(ForeignKey("transformation_targets.id"), nullable=False, index=True)
    write_mode: Mapped[str] = mapped_column(String(30), nullable=False, default="overwrite")
    infra_mode: Mapped[str] = mapped_column(String(40), nullable=False, default="auto")
    size_threshold_mb: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class LoadingRun(Base):
    __tablename__ = "loading_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    loading_job_id: Mapped[int] = mapped_column(ForeignKey("loading_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    detected_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    selected_infra: Mapped[str] = mapped_column(String(40), nullable=False)
    records_loaded: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_location: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


DataSourceType = Literal["flat_files", "rdbms", "no_sql_db", "graph_db", "datalake"]
FlatFileFormat = Literal["csv", "json", "xml", "parquet"]


class DataDefinitionCreate(BaseModel):
    definition_name: str = Field(min_length=1, max_length=200)
    data_source_type: DataSourceType
    data_format: FlatFileFormat | None = None
    file_path: str | None = Field(default=None, max_length=1024)

    @field_validator("definition_name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Definition name cannot be blank")
        return value

    @field_validator("file_path")
    @classmethod
    def trim_file_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def validate_format(self):
        if self.data_source_type == "flat_files" and self.data_format is None:
            raise ValueError("Select a file format for flat_files")
        if self.data_source_type != "flat_files":
            self.data_format = None
            self.file_path = None
        return self


class DataDefinitionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    definition_name: str
    data_source_type: str
    data_format: str | None
    file_path: str | None = None
    created_at: datetime


def upload_bytes_to_s3(file_name: str, content: bytes, content_type: str | None = None) -> tuple[str, str]:
    """Upload flat-file bytes to the configured S3 bucket and return (safe_file_name, s3_uri)."""
    safe_name = Path(file_name or "upload").name
    s3_key = f"{S3_FLAT_FILES_PREFIX}/{safe_name}" if S3_FLAT_FILES_PREFIX else safe_name
    s3_uri = f"s3://{S3_FLAT_FILES_BUCKET}/{s3_key}"
    client_kwargs = {"region_name": AWS_REGION} if AWS_REGION else {}
    put_kwargs = {"Bucket": S3_FLAT_FILES_BUCKET, "Key": s3_key, "Body": content}
    if content_type:
        put_kwargs["ContentType"] = content_type
    try:
        s3_client = boto3.client("s3", **client_kwargs)
        s3_client.put_object(**put_kwargs)
    except (NoCredentialsError, BotoCoreError, ClientError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not upload file to {s3_uri}: {exc}",
        ) from exc
    return safe_name, s3_uri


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
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.on_event("startup")
def create_tables() -> None:
    """Create the DPP-owned tables and ensure schema migrations when the API starts."""
    try:
        Base.metadata.create_all(bind=engine)
        with engine.begin() as conn:
            conn.execute(
                text("ALTER TABLE data_definitions ADD COLUMN IF NOT EXISTS file_path VARCHAR(1024)")
            )
            conn.execute(
                text("ALTER TABLE transformation_targets ADD COLUMN IF NOT EXISTS source_definition_id INTEGER")
            )
            conn.execute(
                text("ALTER TABLE transformation_targets ADD COLUMN IF NOT EXISTS source_name VARCHAR(200)")
            )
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
    if payload.data_source_type == "flat_files" and not payload.file_path:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide a file path or upload a file for flat_files.",
        )
    definition = DataDefinition(
        definition_name=payload.definition_name,
        data_source_type=payload.data_source_type,
        data_format=payload.data_format,
        file_path=payload.file_path,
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
    if payload.data_source_type != "flat_files":
        definition.file_path = None
    elif payload.file_path is not None:
        definition.file_path = payload.file_path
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
    file_name, s3_uri = upload_bytes_to_s3(file.filename or "upload", content, file.content_type)
    existing_file = db.scalar(
        select(DataDefinitionFile).where(DataDefinitionFile.definition_id == definition_id)
    )
    try:
        definition.file_path = s3_uri
        if existing_file:
            existing_file.file_name = file_name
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
        return {"definition_id": definition_id, "file_name": file_name, "file_path": s3_uri}
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not save the uploaded file metadata to PostgreSQL.",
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
    file_name, s3_uri = upload_bytes_to_s3(file.filename or "upload", content, file.content_type)
    definition = DataDefinition(
        definition_name=payload.definition_name,
        data_source_type=payload.data_source_type,
        data_format=payload.data_format,
        file_path=s3_uri,
    )
    try:
        db.add(definition)
        db.flush()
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


ExtractionMode = Literal["full", "incremental"]
ComputeMode = Literal["auto", "python", "glue", "emr_serverless", "databricks", "dataflow"]


class ExtractionJobCreate(BaseModel):
    job_name: str = Field(min_length=1, max_length=200)
    definition_id: int
    extraction_mode: ExtractionMode = "full"
    watermark_column: str | None = Field(default=None, max_length=120)
    compute_mode: ComputeMode = "auto"
    size_threshold_mb: int = Field(default=100, ge=1, le=100000)
    staging_path: str | None = Field(default=None, max_length=1024)
    options: dict[str, Any] | None = None

    @field_validator("job_name")
    @classmethod
    def trim_job_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Job name cannot be blank")
        return value

    @field_validator("watermark_column", "staging_path")
    @classmethod
    def trim_optional_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class ExtractionJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_name: str
    definition_id: int
    extraction_mode: str
    watermark_column: str | None
    compute_mode: str
    size_threshold_mb: int
    staging_path: str | None
    options: dict[str, Any] | None
    created_at: datetime


class ExtractionPreviewRequest(BaseModel):
    definition_id: int
    size_threshold_mb: int = Field(default=100, ge=1, le=100000)
    options: dict[str, Any] | None = None
    limit: int = Field(default=5, ge=1, le=50)


class ExtractionRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int
    status: str
    detected_size_bytes: int | None
    selected_engine: str
    records_extracted: int | None
    output_path: str | None
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None


@app.get("/api/extractions", response_model=list[ExtractionJobRead])
def list_extraction_jobs(db: Session = Depends(get_db)):
    statement = select(ExtractionJob).order_by(ExtractionJob.created_at.desc(), ExtractionJob.id.desc())
    return db.scalars(statement).all()


@app.post("/api/extractions", response_model=ExtractionJobRead, status_code=status.HTTP_201_CREATED)
def create_extraction_job(payload: ExtractionJobCreate, db: Session = Depends(get_db)):
    definition = db.get(DataDefinition, payload.definition_id)
    if definition is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data definition not found.")
    staging_path = payload.staging_path or f"s3://{S3_FLAT_FILES_BUCKET}/staging/{payload.job_name}.jsonl"
    job = ExtractionJob(
        job_name=payload.job_name,
        definition_id=payload.definition_id,
        extraction_mode=payload.extraction_mode,
        watermark_column=payload.watermark_column if payload.extraction_mode == "incremental" else None,
        compute_mode=payload.compute_mode,
        size_threshold_mb=payload.size_threshold_mb,
        staging_path=staging_path,
        options=payload.options,
    )
    try:
        db.add(job)
        db.commit()
        db.refresh(job)
        return job
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not save the extraction job to PostgreSQL.",
        ) from exc


@app.delete("/api/extractions/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_extraction_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(ExtractionJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Extraction job not found.")
    try:
        db.delete(job)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not delete the extraction job from PostgreSQL.",
        ) from exc


@app.post("/api/extractions/preview")
def preview_extraction_source(payload: ExtractionPreviewRequest, db: Session = Depends(get_db)):
    definition = db.get(DataDefinition, payload.definition_id)
    if definition is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data definition not found.")
    fallback_bytes = None
    if definition.data_source_type == "flat_files" and not definition.file_path:
        stored_file = db.scalar(
            select(DataDefinitionFile).where(DataDefinitionFile.definition_id == definition.id)
        )
        if stored_file is not None:
            fallback_bytes = stored_file.file_content
    try:
        return preview_definition(
            definition,
            threshold_mb=payload.size_threshold_mb,
            options=payload.options,
            limit=payload.limit,
            fallback_bytes=fallback_bytes,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Preview failed: {exc}",
        ) from exc


@app.post("/api/extractions/{job_id}/run", response_model=ExtractionRunRead, status_code=status.HTTP_201_CREATED)
def run_extraction_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(ExtractionJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Extraction job not found.")
    definition = db.get(DataDefinition, job.definition_id)
    if definition is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Referenced data definition not found.")

    run = ExtractionRun(
        job_id=job.id,
        status="running",
        selected_engine=job.compute_mode,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    try:
        outcome = execute_extraction(definition, job)
        run.status = outcome["status"]
        run.detected_size_bytes = outcome["detected_size_bytes"]
        run.selected_engine = outcome["selected_engine"]
        run.records_extracted = outcome["records_extracted"]
        run.output_path = outcome["output_path"]
        run.error_message = outcome["error_message"]
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        return run
    except HTTPException as exc:
        run.status = "failed"
        run.error_message = str(exc.detail)
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        raise
    except Exception as exc:
        run.status = "failed"
        run.error_message = str(exc)
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Extraction failed: {exc}",
        ) from exc


@app.get("/api/extraction-runs", response_model=list[ExtractionRunRead])
def list_recent_extraction_runs(db: Session = Depends(get_db)):
    statement = select(ExtractionRun).order_by(ExtractionRun.started_at.desc(), ExtractionRun.id.desc()).limit(25)
    return db.scalars(statement).all()


@app.get("/api/extractions/{job_id}/runs", response_model=list[ExtractionRunRead])
def list_job_extraction_runs(job_id: int, db: Session = Depends(get_db)):
    statement = (
        select(ExtractionRun)
        .where(ExtractionRun.job_id == job_id)
        .order_by(ExtractionRun.started_at.desc(), ExtractionRun.id.desc())
        .limit(25)
    )
    return db.scalars(statement).all()


TargetSystemType = Literal[
    "s3_datalake",
    "rds_postgres",
    "snowflake",
    "bigquery",
    "redshift",
    "databricks_lakehouse",
    "parquet_file",
]
RuleCategory = Literal["data_quality", "transformation", "business_rule", "schema_mapping"]
RuleSeverity = Literal["error", "warn"]
WriteMode = Literal["overwrite", "append", "upsert", "merge"]
InfraMode = Literal["auto", "local_python", "aws_glue", "emr_serverless", "databricks", "gcp_dataflow"]


class TransformationRuleItem(BaseModel):
    category: RuleCategory
    rule_type: str = Field(min_length=1, max_length=80)
    column_name: str | None = Field(default=None, max_length=120)
    expression: str | None = Field(default=None, max_length=500)
    severity: RuleSeverity = "error"


class TransformationTargetCreate(BaseModel):
    source_definition_id: int | None = None
    source_name: str | None = Field(default=None, max_length=200)
    target_name: str = Field(min_length=1, max_length=200)
    target_type: TargetSystemType
    target_location: str = Field(min_length=1, max_length=1024)
    target_format: str | None = Field(default=None, max_length=30)
    business_requirement: str | None = Field(default=None, max_length=4000)
    rules: list[TransformationRuleItem] = Field(default_factory=list)

    @field_validator("target_name", "target_location")
    @classmethod
    def trim_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Field cannot be blank")
        return value

    @field_validator("source_name", "target_format", "business_requirement")
    @classmethod
    def trim_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class TransformationTargetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_definition_id: int | None = None
    source_name: str | None = None
    target_name: str
    target_type: str
    target_location: str
    target_format: str | None
    business_requirement: str | None
    rules: list[dict[str, Any]]
    created_at: datetime


class LoadingJobCreate(BaseModel):
    job_name: str = Field(min_length=1, max_length=200)
    source_definition_id: int
    target_id: int
    write_mode: WriteMode = "overwrite"
    infra_mode: InfraMode = "auto"
    size_threshold_mb: int = Field(default=100, ge=1, le=100000)

    @field_validator("job_name")
    @classmethod
    def trim_loading_job_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Job name cannot be blank")
        return value


class LoadingJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_name: str
    source_definition_id: int
    target_id: int
    write_mode: str
    infra_mode: str
    size_threshold_mb: int
    created_at: datetime


class LoadingRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    loading_job_id: int
    status: str
    detected_size_bytes: int | None
    selected_infra: str
    records_loaded: int | None
    target_location: str | None
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None


@app.get("/api/transformations", response_model=list[TransformationTargetRead])
def list_transformations(db: Session = Depends(get_db)):
    statement = select(TransformationTarget).order_by(
        TransformationTarget.created_at.desc(), TransformationTarget.id.desc()
    )
    return db.scalars(statement).all()


@app.post("/api/transformations", response_model=TransformationTargetRead, status_code=status.HTTP_201_CREATED)
def create_transformation(payload: TransformationTargetCreate, db: Session = Depends(get_db)):
    source_name = payload.source_name
    if payload.source_definition_id is not None:
        source_def = db.get(DataDefinition, payload.source_definition_id)
        if source_def is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source data definition not found.")
        source_name = source_name or source_def.definition_name
    target = TransformationTarget(
        source_definition_id=payload.source_definition_id,
        source_name=source_name,
        target_name=payload.target_name,
        target_type=payload.target_type,
        target_location=payload.target_location,
        target_format=payload.target_format,
        business_requirement=payload.business_requirement,
        rules=[rule.model_dump() for rule in payload.rules],
    )
    try:
        db.add(target)
        db.commit()
        db.refresh(target)
        return target
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not save transformation target to PostgreSQL.",
        ) from exc


@app.put("/api/transformations/{target_id}", response_model=TransformationTargetRead)
def update_transformation(target_id: int, payload: TransformationTargetCreate, db: Session = Depends(get_db)):
    target = db.get(TransformationTarget, target_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transformation target not found.")
    source_name = payload.source_name
    if payload.source_definition_id is not None:
        source_def = db.get(DataDefinition, payload.source_definition_id)
        if source_def is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source data definition not found.")
        source_name = source_name or source_def.definition_name
    target.source_definition_id = payload.source_definition_id
    target.source_name = source_name
    target.target_name = payload.target_name
    target.target_type = payload.target_type
    target.target_location = payload.target_location
    target.target_format = payload.target_format
    target.business_requirement = payload.business_requirement
    target.rules = [rule.model_dump() for rule in payload.rules]
    try:
        db.commit()
        db.refresh(target)
        return target
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not update transformation target in PostgreSQL.",
        ) from exc


@app.delete("/api/transformations/{target_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transformation(target_id: int, db: Session = Depends(get_db)):
    target = db.get(TransformationTarget, target_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transformation target not found.")
    try:
        db.delete(target)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Could not delete transformation target (it may be referenced by a loading job).",
        ) from exc


@app.get("/api/loadings", response_model=list[LoadingJobRead])
def list_loading_jobs(db: Session = Depends(get_db)):
    statement = select(LoadingJob).order_by(LoadingJob.created_at.desc(), LoadingJob.id.desc())
    return db.scalars(statement).all()


@app.post("/api/loadings", response_model=LoadingJobRead, status_code=status.HTTP_201_CREATED)
def create_loading_job(payload: LoadingJobCreate, db: Session = Depends(get_db)):
    if db.get(DataDefinition, payload.source_definition_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source data definition not found.")
    if db.get(TransformationTarget, payload.target_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transformation target not found.")
    job = LoadingJob(
        job_name=payload.job_name,
        source_definition_id=payload.source_definition_id,
        target_id=payload.target_id,
        write_mode=payload.write_mode,
        infra_mode=payload.infra_mode,
        size_threshold_mb=payload.size_threshold_mb,
    )
    try:
        db.add(job)
        db.commit()
        db.refresh(job)
        return job
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not save loading job to PostgreSQL.",
        ) from exc


@app.delete("/api/loadings/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_loading_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(LoadingJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Loading job not found.")
    try:
        db.delete(job)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not delete loading job from PostgreSQL.",
        ) from exc


@app.post("/api/loadings/{job_id}/run", response_model=LoadingRunRead, status_code=status.HTTP_201_CREATED)
def run_loading_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(LoadingJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Loading job not found.")
    source_def = db.get(DataDefinition, job.source_definition_id)
    target = db.get(TransformationTarget, job.target_id)
    if source_def is None or target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source definition or target missing.")

    run = LoadingRun(
        loading_job_id=job.id,
        status="running",
        selected_infra=job.infra_mode,
        target_location=target.target_location,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    try:
        outcome = execute_loading(source_def, target, job)
        run.status = outcome["status"]
        run.detected_size_bytes = outcome["detected_size_bytes"]
        run.selected_infra = outcome["selected_infra"]
        run.records_loaded = outcome["records_loaded"]
        run.target_location = outcome["target_location"]
        run.error_message = outcome["error_message"]
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        return run
    except HTTPException as exc:
        run.status = "failed"
        run.error_message = str(exc.detail)
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        raise
    except Exception as exc:
        run.status = "failed"
        run.error_message = str(exc)
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Loading failed: {exc}",
        ) from exc


@app.get("/api/loading-runs", response_model=list[LoadingRunRead])
def list_recent_loading_runs(db: Session = Depends(get_db)):
    statement = select(LoadingRun).order_by(LoadingRun.started_at.desc(), LoadingRun.id.desc()).limit(25)
    return db.scalars(statement).all()


class FieldMappingItem(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    source_id: int
    source_field: str = Field(min_length=1, max_length=200)
    target_id: int
    target_field: str = Field(min_length=1, max_length=200)
    transform_op: str = Field(default="direct", max_length=80)
    expression: str | None = Field(default=None, max_length=500)
    dq_rule: str | None = Field(default=None, max_length=80)


class TransformationGraphCreate(BaseModel):
    graph_name: str = Field(min_length=1, max_length=200)
    source_definition_ids: list[int] = Field(default_factory=list)
    target_ids: list[int] = Field(default_factory=list)
    field_mappings: list[FieldMappingItem] = Field(default_factory=list)

    @field_validator("graph_name")
    @classmethod
    def trim_graph_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Graph name cannot be blank")
        return value


class TransformationGraphRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    graph_name: str
    source_definition_ids: list[int]
    target_ids: list[int]
    field_mappings: list[dict[str, Any]]
    created_at: datetime


@app.get("/api/transformation-graphs", response_model=list[TransformationGraphRead])
def list_transformation_graphs(db: Session = Depends(get_db)):
    statement = select(TransformationGraph).order_by(
        TransformationGraph.created_at.desc(), TransformationGraph.id.desc()
    )
    return db.scalars(statement).all()


@app.post("/api/transformation-graphs", response_model=TransformationGraphRead, status_code=status.HTTP_201_CREATED)
def create_transformation_graph(payload: TransformationGraphCreate, db: Session = Depends(get_db)):
    graph = TransformationGraph(
        graph_name=payload.graph_name,
        source_definition_ids=payload.source_definition_ids,
        target_ids=payload.target_ids,
        field_mappings=[m.model_dump() for m in payload.field_mappings],
    )
    try:
        db.add(graph)
        db.commit()
        db.refresh(graph)
        return graph
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not save transformation graph to PostgreSQL.",
        ) from exc


@app.delete("/api/transformation-graphs/{graph_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transformation_graph(graph_id: int, db: Session = Depends(get_db)):
    graph = db.get(TransformationGraph, graph_id)
    if graph is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transformation graph not found.")
    try:
        db.delete(graph)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not delete transformation graph from PostgreSQL.",
        ) from exc
