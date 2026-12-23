"""Pydantic schemas for Loading Service."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

WriteMode = Literal["overwrite", "append", "upsert", "merge"]
InfraMode = Literal["auto", "local_python", "aws_glue", "emr_serverless", "databricks", "gcp_dataflow"]


class LoadingJobCreate(BaseModel):
    job_name: str = Field(min_length=1, max_length=200)
    source_definition_id: int
    target_id: int | None = None
    graph_id: int | None = None
    target_definition_id: int | None = None
    target_table_name: str | None = Field(default=None, max_length=200)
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

    @field_validator("target_table_name")
    @classmethod
    def trim_target_table(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class LoadingJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_name: str
    source_definition_id: int
    target_id: int | None = None
    graph_id: int | None = None
    target_definition_id: int | None = None
    target_table_name: str | None = None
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
