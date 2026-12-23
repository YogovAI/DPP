"""SQLAlchemy models for Extraction Service."""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.core.database import Base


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
