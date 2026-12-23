"""SQLAlchemy models for Data Definitions."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.core.database import Base


class DataDefinition(Base):
    __tablename__ = "data_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    definition_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    data_source_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    data_format: Mapped[str | None] = mapped_column(String(30), nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    connection_details: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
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
