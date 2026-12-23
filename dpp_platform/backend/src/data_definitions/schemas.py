"""Pydantic schemas for Data Definitions."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DataSourceType = Literal["flat_files", "rdbms", "no_sql_db", "graph_db", "datalake"]
FlatFileFormat = Literal["csv", "json", "xml", "parquet"]
RdbmsEngine = Literal["postgres", "mysql", "mssql", "oracle"]


class RdbmsConnectionDetails(BaseModel):
    db_engine: RdbmsEngine = "postgres"
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=200)
    username: str = Field(min_length=1, max_length=200)
    password: str | None = Field(default=None, max_length=500)
    sslmode: str | None = Field(default="require", max_length=40)
    schema_name: str | None = Field(default=None, max_length=200)
    table_name: str | None = Field(default=None, max_length=200)

    @field_validator("host", "database", "username")
    @classmethod
    def trim_conn_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Connection field cannot be blank")
        return value

    @field_validator("sslmode", "schema_name", "table_name")
    @classmethod
    def trim_conn_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class DataDefinitionCreate(BaseModel):
    definition_name: str = Field(min_length=1, max_length=200)
    data_source_type: DataSourceType
    data_format: FlatFileFormat | None = None
    file_path: str | None = Field(default=None, max_length=1024)
    connection_details: RdbmsConnectionDetails | None = None

    @field_validator("definition_name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Definition name cannot be blank")
        return value

    @field_validator("file_path")
    @classmethod
    def trim_file_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def validate_format(self):
        if self.data_source_type == "flat_files" and self.data_format is None:
            raise ValueError("Select a file format for flat_files")
        if self.data_source_type != "flat_files":
            self.data_format = None
            self.file_path = None
        if self.data_source_type != "rdbms":
            self.connection_details = None
        return self


class DataDefinitionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    definition_name: str
    data_source_type: str
    data_format: str | None
    file_path: str | None = None
    connection_details: dict[str, Any] | None = None
    created_at: datetime

    @field_validator("connection_details", mode="before")
    @classmethod
    def mask_password(cls, value: Any) -> dict[str, Any] | None:
        if not isinstance(value, dict):
            return None
        sanitized = dict(value)
        sanitized["has_password"] = bool(sanitized.get("password"))
        sanitized.pop("password", None)
        return sanitized
