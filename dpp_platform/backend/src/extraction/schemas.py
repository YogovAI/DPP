"""Pydantic schemas for Extraction Service."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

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
    table_name: str | None = Field(default=None, max_length=200)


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
