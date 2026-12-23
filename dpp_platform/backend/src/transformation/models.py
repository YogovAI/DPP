"""SQLAlchemy models for Transformation Service."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.core.database import Base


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
    target_table_names: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
