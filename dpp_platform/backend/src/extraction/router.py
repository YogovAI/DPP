"""FastAPI router for Extraction Service."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.src.core.config import S3_FLAT_FILES_BUCKET
from backend.src.core.database import get_db
from backend.src.data_definitions.models import DataDefinition, DataDefinitionFile
from backend.src.extraction.models import ExtractionJob, ExtractionRun
from backend.src.extraction.schemas import (
    ExtractionJobCreate,
    ExtractionJobRead,
    ExtractionPreviewRequest,
    ExtractionRunRead,
)
from backend.src.extraction.service import (
    execute_extraction,
    preview_definition,
    preview_postgres_table,
)

router = APIRouter(tags=["Extraction Service"])


@router.get("/api/extractions", response_model=list[ExtractionJobRead])
def list_extraction_jobs(db: Session = Depends(get_db)):
    statement = select(ExtractionJob).order_by(ExtractionJob.created_at.desc(), ExtractionJob.id.desc())
    return db.scalars(statement).all()


@router.post("/api/extractions", response_model=ExtractionJobRead, status_code=status.HTTP_201_CREATED)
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


@router.delete("/api/extractions/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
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


@router.post("/api/extractions/preview")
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

    if definition.data_source_type == "rdbms" and isinstance(definition.connection_details, dict):
        table = (payload.table_name or definition.connection_details.get("table_name") or "").strip()
        if definition.connection_details.get("db_engine") == "postgres" and table:
            return preview_postgres_table(definition, table_name=table, limit=payload.limit)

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


@router.post("/api/extractions/{job_id}/run", response_model=ExtractionRunRead, status_code=status.HTTP_201_CREATED)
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


@router.get("/api/extraction-runs", response_model=list[ExtractionRunRead])
def list_recent_extraction_runs(db: Session = Depends(get_db)):
    statement = select(ExtractionRun).order_by(ExtractionRun.started_at.desc(), ExtractionRun.id.desc()).limit(25)
    return db.scalars(statement).all()


@router.get("/api/extractions/{job_id}/runs", response_model=list[ExtractionRunRead])
def list_job_extraction_runs(job_id: int, db: Session = Depends(get_db)):
    statement = (
        select(ExtractionRun)
        .where(ExtractionRun.job_id == job_id)
        .order_by(ExtractionRun.started_at.desc(), ExtractionRun.id.desc())
        .limit(25)
    )
    return db.scalars(statement).all()
