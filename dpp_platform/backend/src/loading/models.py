"""SQLAlchemy models for Loading Service."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.core.database import Base


class LoadingJob(Base):
    __tablename__ = "loading_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    source_definition_id: Mapped[int] = mapped_column(ForeignKey("data_definitions.id"), nullable=False, index=True)
    target_id: Mapped[int | None] = mapped_column(ForeignKey("transformation_targets.id"), nullable=True, index=True)
    graph_id: Mapped[int | None] = mapped_column(ForeignKey("transformation_graphs.id"), nullable=True, index=True)
    target_definition_id: Mapped[int | None] = mapped_column(ForeignKey("data_definitions.id"), nullable=True, index=True)
    target_table_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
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
