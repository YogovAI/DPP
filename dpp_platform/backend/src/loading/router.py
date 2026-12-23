"""FastAPI router for Loading Service."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.src.core.database import get_db
from backend.src.data_definitions.models import DataDefinition, DataDefinitionFile
from backend.src.loading.models import LoadingJob, LoadingRun
from backend.src.loading.schemas import LoadingJobCreate, LoadingJobRead, LoadingRunRead
from backend.src.loading.service import execute_loading
from backend.src.transformation.models import TransformationGraph, TransformationTarget

router = APIRouter(tags=["Loading Service"])


@router.get("/api/loadings", response_model=list[LoadingJobRead])
def list_loading_jobs(db: Session = Depends(get_db)):
    statement = select(LoadingJob).order_by(LoadingJob.created_at.desc(), LoadingJob.id.desc())
    return db.scalars(statement).all()


@router.post("/api/loadings", response_model=LoadingJobRead, status_code=status.HTTP_201_CREATED)
def create_loading_job(payload: LoadingJobCreate, db: Session = Depends(get_db)):
    if db.get(DataDefinition, payload.source_definition_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source data definition not found.")
    if payload.target_id is not None and db.get(TransformationTarget, payload.target_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transformation target not found.")
    if payload.graph_id is not None and db.get(TransformationGraph, payload.graph_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transformation graph not found.")
    if payload.target_definition_id is not None and db.get(DataDefinition, payload.target_definition_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target database definition not found.")
    if payload.target_id is None and payload.target_definition_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Select a target database definition or a transformation target.",
        )
    job = LoadingJob(
        job_name=payload.job_name,
        source_definition_id=payload.source_definition_id,
        target_id=payload.target_id,
        graph_id=payload.graph_id,
        target_definition_id=payload.target_definition_id,
        target_table_name=payload.target_table_name,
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


@router.delete("/api/loadings/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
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


@router.post("/api/loadings/{job_id}/run", response_model=LoadingRunRead, status_code=status.HTTP_201_CREATED)
def run_loading_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(LoadingJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Loading job not found.")
    source_def = db.get(DataDefinition, job.source_definition_id)
    if source_def is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source data definition missing.")
    target = db.get(TransformationTarget, job.target_id) if job.target_id else None
    graph = db.get(TransformationGraph, job.graph_id) if job.graph_id else None
    target_def = db.get(DataDefinition, job.target_definition_id) if job.target_definition_id else None

    fallback_bytes = None
    if source_def.data_source_type == "flat_files" and not source_def.file_path:
        stored_file = db.scalar(
            select(DataDefinitionFile).where(DataDefinitionFile.definition_id == source_def.id)
        )
        if stored_file is not None:
            fallback_bytes = stored_file.file_content

    initial_target_loc = None
    if target_def and target_def.data_source_type == "rdbms" and isinstance(target_def.connection_details, dict):
        ci = target_def.connection_details
        tbl = job.target_table_name or ci.get("table_name") or ""
        initial_target_loc = f"postgres://{ci.get('host')}:{ci.get('port') or 5432}/{ci.get('database')}/{ci.get('schema_name') or 'public'}.{tbl}"
    elif target:
        initial_target_loc = target.target_location

    run = LoadingRun(
        loading_job_id=job.id,
        status="running",
        selected_infra=job.infra_mode,
        target_location=initial_target_loc,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    try:
        outcome = execute_loading(
            source_def,
            target,
            job,
            graph=graph,
            target_def=target_def,
            fallback_bytes=fallback_bytes,
        )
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


@router.get("/api/loading-runs", response_model=list[LoadingRunRead])
def list_recent_loading_runs(db: Session = Depends(get_db)):
    statement = select(LoadingRun).order_by(LoadingRun.started_at.desc(), LoadingRun.id.desc()).limit(25)
    return db.scalars(statement).all()
