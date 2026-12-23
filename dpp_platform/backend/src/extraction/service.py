"""Extraction service: size estimation, engine routing, preview, and execution."""

import csv
import io
import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from fastapi import HTTPException, status

from backend.src.core.config import AWS_REGION, S3_FLAT_FILES_BUCKET

PREVIEW_MAX_BYTES = 256 * 1024


def get_s3_client():
    """Return a boto3 S3 client using configured AWS region if set."""
    kwargs = {"region_name": AWS_REGION} if AWS_REGION else {}
    return boto3.client("s3", **kwargs)


def parse_s3_uri(uri: str) -> tuple[str, str] | None:
    """Parse s3://bucket/key into (bucket, key), or return None if not an S3 URI."""
    if not uri or not uri.startswith("s3://"):
        return None
    parsed = urlparse(uri)
    bucket = parsed.netloc.strip()
    key = parsed.path.lstrip("/")
    if not bucket or not key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid S3 URI: {uri}",
        )
    return bucket, key


def estimate_source_size(file_path: str | None) -> int | None:
    """Return payload size in bytes for S3 or local file paths, or None if unavailable."""
    if not file_path:
        return None
    s3_parts = parse_s3_uri(file_path)
    if s3_parts:
        bucket, key = s3_parts
        try:
            head = get_s3_client().head_object(Bucket=bucket, Key=key)
            return int(head["ContentLength"])
        except (NoCredentialsError, BotoCoreError, ClientError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not inspect {file_path}: {exc}",
            ) from exc

    local_path = Path(file_path)
    if not local_path.exists() or not local_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Local file not found: {file_path}",
        )
    return local_path.stat().st_size


def recommend_engine(size_bytes: int | None, threshold_mb: int = 100) -> str:
    """Choose execution engine based on payload size and threshold."""
    if size_bytes is None:
        return "python"
    threshold_bytes = max(threshold_mb, 1) * 1024 * 1024
    if size_bytes <= threshold_bytes:
        return "python"
    if size_bytes <= 5 * 1024 * 1024 * 1024:
        return "glue"
    return "emr_serverless"


def read_source_bytes(file_path: str | None, max_bytes: int | None = None) -> bytes:
    """Read bytes from an S3 object or local file (optionally bounded for preview)."""
    if not file_path:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No file path configured for this data definition.",
        )
    s3_parts = parse_s3_uri(file_path)
    if s3_parts:
        bucket, key = s3_parts
        get_kwargs: dict[str, Any] = {"Bucket": bucket, "Key": key}
        if max_bytes is not None:
            get_kwargs["Range"] = f"bytes=0-{max_bytes - 1}"
        try:
            obj = get_s3_client().get_object(**get_kwargs)
            return obj["Body"].read()
        except (NoCredentialsError, BotoCoreError, ClientError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not read {file_path}: {exc}",
            ) from exc

    local_path = Path(file_path)
    if not local_path.exists() or not local_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Local file not found: {file_path}",
        )
    with local_path.open("rb") as handle:
        return handle.read(max_bytes) if max_bytes is not None else handle.read()


def write_target_bytes(target_path: str, content: bytes, content_type: str = "application/json") -> str:
    """Write extracted output bytes to S3 or local filesystem."""
    s3_parts = parse_s3_uri(target_path)
    if s3_parts:
        bucket, key = s3_parts
        try:
            get_s3_client().put_object(
                Bucket=bucket,
                Key=key,
                Body=content,
                ContentType=content_type,
            )
            return target_path
        except (NoCredentialsError, BotoCoreError, ClientError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not write staged output to {target_path}: {exc}",
            ) from exc

    local_target = Path(target_path)
    local_target.parent.mkdir(parents=True, exist_ok=True)
    local_target.write_bytes(content)
    return str(local_target)


def parse_flat_file_records(
    raw_bytes: bytes,
    data_format: str | None,
    options: dict[str, Any] | None = None,
    limit: int | None = None,
) -> tuple[list[str], list[dict[str, Any]], str | None]:
    """Parse CSV, JSON, XML, or Parquet bytes into (columns, rows, note)."""
    opts = options or {}
    fmt = (data_format or "").lower()

    if fmt == "csv":
        delimiter = opts.get("delimiter") or ","
        text = raw_bytes.decode(opts.get("encoding") or "utf-8", errors="replace")
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        columns = list(reader.fieldnames or [])
        rows: list[dict[str, Any]] = []
        for idx, row in enumerate(reader):
            if limit is not None and idx >= limit:
                break
            rows.append({str(k): v for k, v in row.items() if k is not None})
        return columns, rows, None

    if fmt == "json":
        text = raw_bytes.decode(opts.get("encoding") or "utf-8", errors="replace").strip()
        if not text:
            return [], [], None
        records: list[dict[str, Any]] = []
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                records = [r if isinstance(r, dict) else {"value": r} for r in parsed]
            elif isinstance(parsed, dict):
                records = [parsed]
            else:
                records = [{"value": parsed}]
        except json.JSONDecodeError:
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                    records.append(item if isinstance(item, dict) else {"value": item})
                except json.JSONDecodeError:
                    break
        if limit is not None:
            records = records[:limit]
        columns = list(records[0].keys()) if records else []
        return columns, records, None

    if fmt == "xml":
        text = raw_bytes.decode(opts.get("encoding") or "utf-8", errors="replace")
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            return [], [], f"XML preview truncated or invalid: {exc}"
        rows = []
        for idx, child in enumerate(list(root)):
            if limit is not None and idx >= limit:
                break
            row = {sub.tag: (sub.text or "").strip() for sub in list(child)}
            if not row and child.attrib:
                row = dict(child.attrib)
            if not row:
                row = {child.tag: (child.text or "").strip()}
            rows.append(row)
        columns = list(rows[0].keys()) if rows else []
        return columns, rows, None

    if fmt == "parquet":
        try:
            import pyarrow.parquet as pq  # type: ignore
        except ImportError:
            return (
                [],
                [],
                "Parquet preview/Core Python parsing requires pyarrow. Size inspection works; install pyarrow or route to Glue/EMR Serverless.",
            )
        table = pq.read_table(io.BytesIO(raw_bytes))
        if limit is not None:
            table = table.slice(0, limit)
        rows = table.to_pylist()
        return list(table.column_names), rows, None

    return [], [], f"Preview not yet supported for format '{data_format}'."


def infer_column_types(columns: list[str], rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Infer basic data types for each column from preview rows."""
    result: list[dict[str, str]] = []
    for col in columns:
        samples = [r.get(col) for r in rows if r.get(col) not in (None, "")]
        if not samples:
            result.append({"name": col, "type": "string"})
            continue
        inferred = "string"
        if all(isinstance(v, bool) or str(v).strip().lower() in ("true", "false") for v in samples):
            inferred = "boolean"
        else:
            all_int = True
            all_float = True
            for v in samples:
                s = str(v).strip().replace(",", "")
                try:
                    int(s)
                except ValueError:
                    all_int = False
                try:
                    float(s)
                except ValueError:
                    all_float = False
            if all_int:
                inferred = "integer"
            elif all_float:
                inferred = "float"
        result.append({"name": col, "type": inferred})
    return result


def preview_postgres_table(definition: Any, table_name: str | None = None, limit: int = 5) -> dict[str, Any]:
    """Fetch column metadata (with data types) and sample rows from a PostgreSQL table."""
    conn_info = definition.connection_details
    table = (table_name or conn_info.get("table_name") or "").strip()
    schema = conn_info.get("schema_name") or "public"
    try:
        import psycopg  # type: ignore
        from psycopg import sql  # type: ignore

        conn = psycopg.connect(
            host=conn_info["host"],
            port=int(conn_info.get("port") or 5432),
            dbname=conn_info["database"],
            user=conn_info["username"],
            password=conn_info.get("password") or "",
            sslmode=conn_info.get("sslmode") or "prefer",
            connect_timeout=5,
        )
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT column_name, data_type
                    FROM information_schema.columns
                    WHERE table_schema = %s AND table_name = %s
                    ORDER BY ordinal_position
                    """,
                    (schema, table),
                )
                column_types = [{"name": r[0], "type": r[1]} for r in cur.fetchall()]
                query = sql.SQL("SELECT * FROM {}.{} LIMIT %s").format(
                    sql.Identifier(schema),
                    sql.Identifier(table),
                )
                cur.execute(query, (limit,))
                cols = [desc.name for desc in (cur.description or [])]
                if not column_types:
                    column_types = [{"name": c, "type": "unknown"} for c in cols]
                rows_data = [
                    {col: (None if val is None else str(val)) for col, val in zip(cols, row)}
                    for row in cur.fetchall()
                ]
        finally:
            conn.close()
        return {
            "definition_id": definition.id,
            "data_source_type": definition.data_source_type,
            "data_format": "postgres",
            "file_path": f"postgres://{conn_info['host']}:{conn_info.get('port') or 5432}/{conn_info['database']}/{schema}.{table}",
            "size_bytes": None,
            "recommended_engine": "python",
            "columns": cols,
            "column_types": column_types,
            "rows": rows_data,
            "note": None,
        }
    except Exception as exc:
        return {
            "definition_id": definition.id,
            "data_source_type": definition.data_source_type,
            "data_format": "postgres",
            "file_path": f"postgres://{conn_info['host']}:{conn_info.get('port') or 5432}/{conn_info['database']}/{schema}.{table}",
            "size_bytes": None,
            "recommended_engine": "python",
            "columns": [],
            "column_types": [],
            "rows": [],
            "note": f"Could not preview table '{schema}.{table}': {exc}",
        }


def preview_definition(
    definition: Any,
    threshold_mb: int = 100,
    options: dict[str, Any] | None = None,
    limit: int = 5,
    fallback_bytes: bytes | None = None,
) -> dict[str, Any]:
    """Inspect a DataDefinition: estimate size, recommend engine, and return sample rows."""
    if definition.data_source_type != "flat_files":
        return {
            "definition_id": definition.id,
            "data_source_type": definition.data_source_type,
            "data_format": definition.data_format,
            "file_path": definition.file_path,
            "size_bytes": None,
            "recommended_engine": "python",
            "columns": [],
            "column_types": [],
            "rows": [],
            "note": f"Connector preview for '{definition.data_source_type}' is ready for connector metadata.",
        }

    if not definition.file_path:
        if fallback_bytes is None:
            return {
                "definition_id": definition.id,
                "data_source_type": definition.data_source_type,
                "data_format": definition.data_format,
                "file_path": None,
                "size_bytes": None,
                "recommended_engine": "python",
                "columns": [],
                "column_types": [],
                "rows": [],
                "note": "No file path configured for this definition. Edit it in Data Definitions to add a path or upload a file to S3.",
            }
        size_bytes = len(fallback_bytes)
        engine = recommend_engine(size_bytes, threshold_mb)
        columns, rows, note = parse_flat_file_records(
            fallback_bytes[:PREVIEW_MAX_BYTES] if (definition.data_format or "").lower() != "parquet" else fallback_bytes,
            definition.data_format,
            options=options,
            limit=limit,
        )
        return {
            "definition_id": definition.id,
            "data_source_type": definition.data_source_type,
            "data_format": definition.data_format,
            "file_path": "(stored in RDS)",
            "size_bytes": size_bytes,
            "recommended_engine": engine,
            "columns": columns,
            "column_types": infer_column_types(columns, rows),
            "rows": rows,
            "note": note,
        }

    size_bytes = estimate_source_size(definition.file_path)
    engine = recommend_engine(size_bytes, threshold_mb)
    fmt = (definition.data_format or "").lower()
    max_bytes = None if fmt == "parquet" and (size_bytes or 0) <= 25 * 1024 * 1024 else PREVIEW_MAX_BYTES
    if fmt == "parquet" and (size_bytes or 0) > 25 * 1024 * 1024:
        return {
            "definition_id": definition.id,
            "data_source_type": definition.data_source_type,
            "data_format": definition.data_format,
            "file_path": definition.file_path,
            "size_bytes": size_bytes,
            "recommended_engine": engine,
            "columns": [],
            "column_types": [],
            "rows": [],
            "note": "Parquet file exceeds 25 MB preview limit; route to Glue or EMR Serverless.",
        }

    raw_bytes = read_source_bytes(definition.file_path, max_bytes=max_bytes)
    columns, rows, note = parse_flat_file_records(raw_bytes, definition.data_format, options=options, limit=limit)
    return {
        "definition_id": definition.id,
        "data_source_type": definition.data_source_type,
        "data_format": definition.data_format,
        "file_path": definition.file_path,
        "size_bytes": size_bytes,
        "recommended_engine": engine,
        "columns": columns,
        "column_types": infer_column_types(columns, rows),
        "rows": rows,
        "note": note,
    }


def execute_extraction(definition: Any, job: Any) -> dict[str, Any]:
    """Run an extraction job using Core Python or dispatch to a distributed engine."""
    size_bytes = estimate_source_size(definition.file_path) if definition.data_source_type == "flat_files" else None
    selected_engine = (
        recommend_engine(size_bytes, job.size_threshold_mb)
        if job.compute_mode == "auto"
        else job.compute_mode
    )

    if selected_engine == "python":
        if definition.data_source_type != "flat_files":
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail=f"Core Python extraction for '{definition.data_source_type}' requires connector configuration.",
            )
        raw_bytes = read_source_bytes(definition.file_path)
        _, records, note = parse_flat_file_records(raw_bytes, definition.data_format, options=job.options)
        if note and not records:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=note)

        staged_payload = "\n".join(json.dumps(row, default=str) for row in records).encode("utf-8")
        target_path = job.staging_path or f"s3://{S3_FLAT_FILES_BUCKET}/staging/{job.job_name}.jsonl"
        output_path = write_target_bytes(target_path, staged_payload, content_type="application/x-ndjson")
        return {
            "status": "succeeded",
            "detected_size_bytes": size_bytes,
            "selected_engine": selected_engine,
            "records_extracted": len(records),
            "output_path": output_path,
            "error_message": None,
        }

    if selected_engine == "glue":
        glue_job_name = os.getenv("GLUE_EXTRACTION_JOB_NAME", "").strip()
        if not glue_job_name:
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail="Payload routed to AWS Glue, but GLUE_EXTRACTION_JOB_NAME is not configured in .env.",
            )
        glue_client = boto3.client("glue", **({"region_name": AWS_REGION} if AWS_REGION else {}))
        resp = glue_client.start_job_run(
            JobName=glue_job_name,
            Arguments={
                "--SOURCE_PATH": definition.file_path or "",
                "--TARGET_PATH": job.staging_path or "",
                "--DATA_FORMAT": definition.data_format or "",
            },
        )
        return {
            "status": "running",
            "detected_size_bytes": size_bytes,
            "selected_engine": selected_engine,
            "records_extracted": None,
            "output_path": job.staging_path,
            "error_message": f"Glue JobRunId: {resp.get('JobRunId')}",
        }

    if selected_engine == "emr_serverless":
        app_id = os.getenv("EMR_SERVERLESS_APP_ID", "").strip()
        role_arn = os.getenv("EMR_SERVERLESS_ROLE_ARN", "").strip()
        script_uri = os.getenv("EMR_SERVERLESS_SCRIPT_URI", "").strip()
        if not (app_id and role_arn and script_uri):
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail="Payload routed to EMR Serverless, but EMR_SERVERLESS_APP_ID / EMR_SERVERLESS_ROLE_ARN / EMR_SERVERLESS_SCRIPT_URI are not configured in .env.",
            )
        emr_client = boto3.client("emr-serverless", **({"region_name": AWS_REGION} if AWS_REGION else {}))
        resp = emr_client.start_job_run(
            applicationId=app_id,
            executionRoleArn=role_arn,
            name=job.job_name,
            jobDriver={
                "sparkSubmit": {
                    "entryPoint": script_uri,
                    "entryPointArguments": [
                        definition.file_path or "",
                        job.staging_path or "",
                        definition.data_format or "",
                    ],
                }
            },
        )
        return {
            "status": "running",
            "detected_size_bytes": size_bytes,
            "selected_engine": selected_engine,
            "records_extracted": None,
            "output_path": job.staging_path,
            "error_message": f"EMR Serverless JobRunId: {resp.get('jobRunId')}",
        }

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"Engine '{selected_engine}' dispatcher is not configured yet.",
    )
