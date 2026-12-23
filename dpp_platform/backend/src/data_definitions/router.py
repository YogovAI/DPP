"""FastAPI router for Data Definitions."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.src.core.database import get_db
from backend.src.data_definitions.models import DataDefinition, DataDefinitionFile
from backend.src.data_definitions.schemas import (
    DataDefinitionCreate,
    DataDefinitionRead,
    DataSourceType,
    FlatFileFormat,
    RdbmsConnectionDetails,
)
from backend.src.data_definitions.service import (
    list_tables_from_postgres,
    test_connection,
    upload_bytes_to_s3,
)

router = APIRouter(prefix="/api/data-definitions", tags=["Data Definitions"])


@router.get("", response_model=list[DataDefinitionRead])
def list_data_definitions(db: Session = Depends(get_db)):
    statement = select(DataDefinition).order_by(DataDefinition.created_at.desc(), DataDefinition.id.desc())
    return db.scalars(statement).all()


@router.post("/test-connection")
def test_rdbms_connection(payload: RdbmsConnectionDetails):
    return test_connection(payload)


@router.post("/list-tables")
def list_rdbms_tables(payload: RdbmsConnectionDetails):
    return list_tables_from_postgres(payload.model_dump())


@router.post("/{definition_id}/list-tables")
def list_saved_rdbms_tables(definition_id: int, db: Session = Depends(get_db)):
    definition = db.get(DataDefinition, definition_id)
    if definition is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data definition not found.")
    if definition.data_source_type != "rdbms" or not isinstance(definition.connection_details, dict):
        return {"tables": [], "schema_name": "public", "note": "Not an RDBMS definition."}
    return list_tables_from_postgres(definition.connection_details)


@router.post("", response_model=DataDefinitionRead, status_code=status.HTTP_201_CREATED)
def create_data_definition(payload: DataDefinitionCreate, db: Session = Depends(get_db)):
    if payload.data_source_type == "flat_files" and not payload.file_path:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide a file path or upload a file for flat_files.",
        )
    if payload.data_source_type == "rdbms" and not payload.connection_details:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide database connection details for rdbms.",
        )
    definition = DataDefinition(
        definition_name=payload.definition_name,
        data_source_type=payload.data_source_type,
        data_format=payload.data_format,
        file_path=payload.file_path,
        connection_details=payload.connection_details.model_dump() if payload.connection_details else None,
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


@router.put("/{definition_id}", response_model=DataDefinitionRead)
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
    if payload.data_source_type != "rdbms":
        definition.connection_details = None
    elif payload.connection_details is not None:
        new_conn = payload.connection_details.model_dump()
        if not new_conn.get("password") and isinstance(definition.connection_details, dict):
            new_conn["password"] = definition.connection_details.get("password")
        definition.connection_details = new_conn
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


@router.post("/{definition_id}/files", status_code=status.HTTP_201_CREATED)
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


@router.post("/with-file", response_model=DataDefinitionRead, status_code=status.HTTP_201_CREATED)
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
