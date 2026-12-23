"""Pydantic schemas for Transformation Service."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TargetSystemType = Literal[
    "s3_datalake",
    "rds_postgres",
    "snowflake",
    "bigquery",
    "redshift",
    "databricks_lakehouse",
    "parquet_file",
]
RuleCategory = Literal["data_quality", "transformation", "business_rule", "schema_mapping"]
RuleSeverity = Literal["error", "warn"]


class TransformationRuleItem(BaseModel):
    category: RuleCategory
    rule_type: str = Field(min_length=1, max_length=80)
    column_name: str | None = Field(default=None, max_length=120)
    expression: str | None = Field(default=None, max_length=500)
    severity: RuleSeverity = "error"


class TransformationTargetCreate(BaseModel):
    source_definition_id: int | None = None
    source_name: str | None = Field(default=None, max_length=200)
    target_name: str = Field(min_length=1, max_length=200)
    target_type: TargetSystemType
    target_location: str = Field(min_length=1, max_length=1024)
    target_format: str | None = Field(default=None, max_length=30)
    business_requirement: str | None = Field(default=None, max_length=4000)
    rules: list[TransformationRuleItem] = Field(default_factory=list)

    @field_validator("target_name", "target_location")
    @classmethod
    def trim_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Field cannot be blank")
        return value

    @field_validator("source_name", "target_format", "business_requirement")
    @classmethod
    def trim_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class TransformationTargetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_definition_id: int | None = None
    source_name: str | None = None
    target_name: str
    target_type: str
    target_location: str
    target_format: str | None
    business_requirement: str | None
    rules: list[dict[str, Any]]
    created_at: datetime


class FieldMappingItem(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    source_id: int
    source_field: str = Field(min_length=1, max_length=200)
    target_id: int
    target_field: str = Field(min_length=1, max_length=200)
    transform_op: str = Field(default="direct", max_length=80)
    expression: str | None = Field(default=None, max_length=500)
    dq_rule: str | None = Field(default=None, max_length=80)


class TransformationGraphCreate(BaseModel):
    graph_name: str = Field(min_length=1, max_length=200)
    source_definition_ids: list[int] = Field(default_factory=list)
    target_ids: list[int] = Field(default_factory=list)
    field_mappings: list[FieldMappingItem] = Field(default_factory=list)
    target_table_names: dict[str, str] = Field(default_factory=dict)

    @field_validator("graph_name")
    @classmethod
    def trim_graph_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Graph name cannot be blank")
        return value


class TransformationGraphRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    graph_name: str
    source_definition_ids: list[int]
    target_ids: list[int]
    field_mappings: list[dict[str, Any]]
    target_table_names: dict[str, str] | None = None
    created_at: datetime
