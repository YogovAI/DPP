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


PREVIEW_MAX_BYTES = 256 * 1024  # 256 KB slice for fast preview on large S3 text files


def get_s3_client():
    """Return a boto3 S3 client using configured AWS region if set."""
    region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION")
    kwargs = {"region_name": region} if region else {}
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
            # Fallback to NDJSON / JSON lines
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
            "rows": rows,
            "note": note,
        }

    size_bytes = estimate_source_size(definition.file_path)
    engine = recommend_engine(size_bytes, threshold_mb)
    fmt = (definition.data_format or "").lower()
    # Read full bytes for Parquet (footer needed) or small files; otherwise read first 256KB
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

        # Stage as newline-delimited JSON so downstream Transformation Service has a uniform format
        staged_payload = "\n".join(json.dumps(row, default=str) for row in records).encode("utf-8")
        default_bucket = (
            os.getenv("S3_FLAT_FILES_BUCKET")
            or os.getenv("AWS_S3_BUCKET")
            or "dpp-flat-files"
        ).strip() or "dpp-flat-files"
        target_path = job.staging_path or f"s3://{default_bucket}/staging/{job.job_name}.jsonl"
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
        region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION")
        glue_client = boto3.client("glue", **({"region_name": region} if region else {}))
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
        region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION")
        emr_client = boto3.client("emr-serverless", **({"region_name": region} if region else {}))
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


def recommend_loading_infra(size_bytes: int | None, threshold_mb: int = 100) -> str:
    """Choose local Core Python vs cloud infra based on payload size."""
    if size_bytes is None:
        return "local_python"
    threshold_bytes = max(threshold_mb, 1) * 1024 * 1024
    if size_bytes <= threshold_bytes:
        return "local_python"
    if size_bytes <= 5 * 1024 * 1024 * 1024:
        return "aws_glue"
    return "emr_serverless"


def apply_basic_rules(records: list[dict[str, Any]], rules: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Apply lightweight Core Python data quality & transformation rules."""
    if not rules:
        return records
    current = [dict(row) for row in records]
    for rule in rules:
        rtype = (rule.get("rule_type") or "").lower()
        col = (rule.get("column_name") or "").strip()
        severity = (rule.get("severity") or "error").lower()
        expr = (rule.get("expression") or "").strip()

        if rtype == "trim_whitespace" and col:
            for row in current:
                if col in row and isinstance(row[col], str):
                    row[col] = row[col].strip()
        elif rtype == "not_null" and col and severity == "error":
            current = [row for row in current if row.get(col) not in (None, "")]
        elif rtype == "deduplicate":
            seen: set[str] = set()
            deduped: list[dict[str, Any]] = []
            for row in current:
                key = str(row.get(col)) if col else json.dumps(row, sort_keys=True, default=str)
                if key not in seen:
                    seen.add(key)
                    deduped.append(row)
            current = deduped
        elif rtype == "default_value" and col:
            for row in current:
                if row.get(col) in (None, ""):
                    row[col] = expr
    return current


def execute_loading(source_def: Any, target: Any, loading_job: Any) -> dict[str, Any]:
    """Execute or dispatch a loading job using local Core Python or cloud infrastructure."""
    size_bytes = (
        estimate_source_size(source_def.file_path)
        if source_def.data_source_type == "flat_files" and source_def.file_path
        else None
    )
    selected_infra = (
        recommend_loading_infra(size_bytes, loading_job.size_threshold_mb)
        if loading_job.infra_mode == "auto"
        else loading_job.infra_mode
    )

    if selected_infra == "local_python":
        if source_def.data_source_type != "flat_files" or not source_def.file_path:
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail=f"Local Core Python loading for '{source_def.data_source_type}' requires connector details.",
            )
        raw_bytes = read_source_bytes(source_def.file_path)
        _, records, note = parse_flat_file_records(raw_bytes, source_def.data_format)
        if note and not records:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=note)

        transformed = apply_basic_rules(records, target.rules)
        target_loc = target.target_location
        if target_loc.startswith("s3://") or "/" in target_loc:
            fmt = (target.target_format or "jsonl").lower()
            if fmt == "csv" and transformed:
                buf = io.StringIO()
                writer = csv.DictWriter(buf, fieldnames=list(transformed[0].keys()))
                writer.writeheader()
                writer.writerows(transformed)
                payload = buf.getvalue().encode("utf-8")
                ctype = "text/csv"
            else:
                payload = "\n".join(json.dumps(r, default=str) for r in transformed).encode("utf-8")
                ctype = "application/x-ndjson"
            written_path = write_target_bytes(target_loc, payload, content_type=ctype)
        else:
            written_path = target_loc

        return {
            "status": "succeeded",
            "detected_size_bytes": size_bytes,
            "selected_infra": selected_infra,
            "records_loaded": len(transformed),
            "target_location": written_path,
            "error_message": None,
        }

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"Routed to cloud infrastructure '{selected_infra}'. Configure its cloud job/cluster credentials in .env to dispatch remotely.",
    )
