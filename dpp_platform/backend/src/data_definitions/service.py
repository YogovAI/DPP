"""S3 upload and RDBMS connectivity helpers for Data Definitions."""

import socket
import time
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from fastapi import HTTPException, status

from backend.src.core.config import AWS_REGION, S3_FLAT_FILES_BUCKET, S3_FLAT_FILES_PREFIX


def upload_bytes_to_s3(file_name: str, content: bytes, content_type: str | None = None) -> tuple[str, str]:
    """Upload flat-file bytes to the configured S3 bucket and return (safe_file_name, s3_uri)."""
    safe_name = Path(file_name or "upload").name
    s3_key = f"{S3_FLAT_FILES_PREFIX}/{safe_name}" if S3_FLAT_FILES_PREFIX else safe_name
    s3_uri = f"s3://{S3_FLAT_FILES_BUCKET}/{s3_key}"
    client_kwargs = {"region_name": AWS_REGION} if AWS_REGION else {}
    put_kwargs = {"Bucket": S3_FLAT_FILES_BUCKET, "Key": s3_key, "Body": content}
    if content_type:
        put_kwargs["ContentType"] = content_type
    try:
        s3_client = boto3.client("s3", **client_kwargs)
        s3_client.put_object(**put_kwargs)
    except (NoCredentialsError, BotoCoreError, ClientError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not upload file to {s3_uri}: {exc}",
        ) from exc
    return safe_name, s3_uri


def test_connection(payload: Any) -> dict[str, Any]:
    """Test RDBMS connectivity (full psycopg check for Postgres, TCP check otherwise)."""
    started = time.perf_counter()
    if payload.db_engine == "postgres":
        try:
            import psycopg  # type: ignore

            conn = psycopg.connect(
                host=payload.host,
                port=payload.port,
                dbname=payload.database,
                user=payload.username,
                password=payload.password or "",
                sslmode=payload.sslmode or "prefer",
                connect_timeout=5,
            )
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
            finally:
                conn.close()
            latency_ms = round((time.perf_counter() - started) * 1000)
            return {
                "ok": True,
                "message": f"Connected successfully to PostgreSQL ({payload.host}:{payload.port}/{payload.database})",
                "latency_ms": latency_ms,
            }
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"PostgreSQL connection failed: {exc}",
            ) from exc

    try:
        with socket.create_connection((payload.host, payload.port), timeout=5):
            pass
        latency_ms = round((time.perf_counter() - started) * 1000)
        return {
            "ok": True,
            "message": f"Reached {payload.db_engine} host {payload.host}:{payload.port} (TCP OK). Install the {payload.db_engine} Python driver for full auth verification.",
            "latency_ms": latency_ms,
        }
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not reach {payload.db_engine} at {payload.host}:{payload.port}: {exc}",
        ) from exc


def list_tables_from_postgres(conn_info: dict[str, Any]) -> dict[str, Any]:
    """Query information_schema.tables for a PostgreSQL connection dict."""
    if conn_info.get("db_engine") != "postgres":
        return {
            "tables": [],
            "schema_name": conn_info.get("schema_name") or "public",
            "note": f"Install the {conn_info.get('db_engine')} driver to list tables automatically; you can enter a new table name manually.",
        }
    schema = conn_info.get("schema_name") or "public"
    try:
        import psycopg  # type: ignore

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
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = %s AND table_type IN ('BASE TABLE', 'VIEW')
                    ORDER BY table_name
                    """,
                    (schema,),
                )
                tables = [row[0] for row in cur.fetchall()]
        finally:
            conn.close()
        return {
            "tables": tables,
            "schema_name": schema,
            "default_table": conn_info.get("table_name") or "",
            "note": f"Found {len(tables)} table(s) in schema '{schema}'." if tables else f"No tables found in schema '{schema}'. Enter a new table name below.",
        }
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not fetch tables from PostgreSQL: {exc}",
        ) from exc
