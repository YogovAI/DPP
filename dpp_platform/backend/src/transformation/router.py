"""FastAPI router for Transformation Service."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.src.core.database import get_db
from backend.src.data_definitions.models import DataDefinition
from backend.src.transformation.models import TransformationGraph, TransformationTarget
from backend.src.transformation.schemas import (
    TransformationGraphCreate,
    TransformationGraphRead,
    TransformationTargetCreate,
    TransformationTargetRead,
)

router = APIRouter(tags=["Transformation Service"])


@router.get("/api/transformations", response_model=list[TransformationTargetRead])
def list_transformations(db: Session = Depends(get_db)):
    statement = select(TransformationTarget).order_by(
        TransformationTarget.created_at.desc(), TransformationTarget.id.desc()
    )
    return db.scalars(statement).all()


@router.post("/api/transformations", response_model=TransformationTargetRead, status_code=status.HTTP_201_CREATED)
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


@router.put("/api/transformations/{target_id}", response_model=TransformationTargetRead)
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


@router.delete("/api/transformations/{target_id}", status_code=status.HTTP_204_NO_CONTENT)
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


@router.get("/api/transformation-graphs", response_model=list[TransformationGraphRead])
def list_transformation_graphs(db: Session = Depends(get_db)):
    statement = select(TransformationGraph).order_by(
        TransformationGraph.created_at.desc(), TransformationGraph.id.desc()
    )
    return db.scalars(statement).all()


@router.post("/api/transformation-graphs", response_model=TransformationGraphRead, status_code=status.HTTP_201_CREATED)
def create_transformation_graph(payload: TransformationGraphCreate, db: Session = Depends(get_db)):
    graph = TransformationGraph(
        graph_name=payload.graph_name,
        source_definition_ids=payload.source_definition_ids,
        target_ids=payload.target_ids,
        field_mappings=[m.model_dump() for m in payload.field_mappings],
        target_table_names=payload.target_table_names,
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


@router.put("/api/transformation-graphs/{graph_id}", response_model=TransformationGraphRead)
def update_transformation_graph(graph_id: int, payload: TransformationGraphCreate, db: Session = Depends(get_db)):
    graph = db.get(TransformationGraph, graph_id)
    if graph is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transformation graph not found.")
    graph.graph_name = payload.graph_name
    graph.source_definition_ids = payload.source_definition_ids
    graph.target_ids = payload.target_ids
    graph.field_mappings = [m.model_dump() for m in payload.field_mappings]
    graph.target_table_names = payload.target_table_names
    try:
        db.commit()
        db.refresh(graph)
        return graph
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not update transformation graph in PostgreSQL.",
        ) from exc


@router.delete("/api/transformation-graphs/{graph_id}", status_code=status.HTTP_204_NO_CONTENT)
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
