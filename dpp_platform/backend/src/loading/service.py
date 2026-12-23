"""Loading service: rule application, infra routing, and file-to-DB loading."""

import csv
import io
import json
from typing import Any

from fastapi import HTTPException, status

from backend.src.extraction.service import (
    estimate_source_size,
    parse_flat_file_records,
    read_source_bytes,
    write_target_bytes,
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


def apply_field_mappings(
    records: list[dict[str, Any]],
    field_mappings: list[dict[str, Any]] | None,
    source_id: int | None = None,
) -> list[dict[str, Any]]:
    """Apply Transformation Graph field-level mappings, ops, and DQ rules."""
    if not field_mappings:
        return records
    relevant = [
        m for m in field_mappings
        if source_id is None or m.get("source_id") is None or m.get("source_id") == source_id
    ]
    if not relevant:
        return records

    transformed: list[dict[str, Any]] = []
    for row in records:
        out: dict[str, Any] = {}
        drop_row = False
        for m in relevant:
            src_field = m.get("source_field") or ""
            tgt_field = (m.get("target_field") or src_field).strip()
            if not tgt_field:
                continue
            val = row.get(src_field)
            op = (m.get("transform_op") or "direct").lower()
            expr = m.get("expression") or ""
            dq = (m.get("dq_rule") or "").lower()

            if op == "trim_whitespace" and isinstance(val, str):
                val = val.strip()
            elif op == "uppercase" and isinstance(val, str):
                val = val.upper()
            elif op == "lowercase" and isinstance(val, str):
                val = val.lower()
            elif op == "default_value" and val in (None, ""):
                val = expr
            elif op == "type_cast" and val not in (None, ""):
                cast_target = expr.strip().lower()
                try:
                    if cast_target in ("int", "integer", "bigint"):
                        val = int(str(val).replace(",", "").strip())
                    elif cast_target in ("float", "double", "decimal", "numeric"):
                        val = float(str(val).replace(",", "").strip())
                    elif cast_target in ("bool", "boolean"):
                        val = str(val).strip().lower() in ("true", "1", "yes")
                    else:
                        val = str(val)
                except (ValueError, TypeError):
                    pass

            if dq == "not_null" and val in (None, ""):
                drop_row = True
                break
            out[tgt_field] = val
        if not drop_row:
            transformed.append(out)
    return transformed


def infer_pg_sql_type(values: list[Any]) -> str:
    """Infer a safe PostgreSQL column type from sample values."""
    non_empty = [v for v in values if v not in (None, "")]
    if not non_empty:
        return "TEXT"
    if all(isinstance(v, bool) or str(v).strip().lower() in ("true", "false") for v in non_empty):
        return "BOOLEAN"
    all_int = True
    all_float = True
    for v in non_empty:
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
        return "BIGINT"
    if all_float:
        return "DOUBLE PRECISION"
    return "TEXT"


def coerce_pg_value(val: Any, sql_type: str) -> Any:
    """Coerce a Python/CSV value to match the inferred PostgreSQL column type."""
    if val in (None, ""):
        return None
    if sql_type == "BOOLEAN":
        if isinstance(val, bool):
            return val
        return str(val).strip().lower() in ("true", "1", "yes")
    if sql_type == "BIGINT":
        try:
            return int(str(val).strip().replace(",", ""))
        except ValueError:
            return None
    if sql_type == "DOUBLE PRECISION":
        try:
            return float(str(val).strip().replace(",", ""))
        except ValueError:
            return None
    return str(val)


def load_records_to_postgres(
    records: list[dict[str, Any]],
    target_def: Any,
    target_table_name: str | None = None,
    write_mode: str = "overwrite",
) -> str:
    """Create table if needed and bulk-insert records into a PostgreSQL target."""
    import psycopg  # type: ignore
    from psycopg import sql  # type: ignore

    conn_info = target_def.connection_details or {}
    if conn_info.get("db_engine") != "postgres":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=f"Direct DB loading is currently implemented for PostgreSQL (got '{conn_info.get('db_engine')}').",
        )
    schema = (conn_info.get("schema_name") or "public").strip()
    table = (target_table_name or conn_info.get("table_name") or "").strip()
    if not table:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Specify a target table name for RDBMS loading.",
        )

    columns: list[str] = list(records[0].keys()) if records else []
    if not columns:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No records to load into the target database table.",
        )

    col_types = {
        col: infer_pg_sql_type([r.get(col) for r in records[:200]])
        for col in columns
    }

    conn = psycopg.connect(
        host=conn_info["host"],
        port=int(conn_info.get("port") or 5432),
        dbname=conn_info["database"],
        user=conn_info["username"],
        password=conn_info.get("password") or "",
        sslmode=conn_info.get("sslmode") or "prefer",
        connect_timeout=10,
    )
    try:
        with conn.cursor() as cur:
            col_defs = [
                sql.SQL("{} {}").format(sql.Identifier(col), sql.SQL(col_types[col]))
                for col in columns
            ]
            create_stmt = sql.SQL("CREATE TABLE IF NOT EXISTS {}.{} ({})").format(
                sql.Identifier(schema),
                sql.Identifier(table),
                sql.SQL(", ").join(col_defs),
            )
            cur.execute(create_stmt)

            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s
                """,
                (schema, table),
            )
            existing_cols = {r[0] for r in cur.fetchall()}
            for col in columns:
                if col not in existing_cols:
                    cur.execute(
                        sql.SQL("ALTER TABLE {}.{} ADD COLUMN IF NOT EXISTS {} {}").format(
                            sql.Identifier(schema),
                            sql.Identifier(table),
                            sql.Identifier(col),
                            sql.SQL(col_types[col]),
                        )
                    )

            if write_mode == "overwrite":
                cur.execute(sql.SQL("TRUNCATE TABLE {}.{}").format(sql.Identifier(schema), sql.Identifier(table)))

            insert_stmt = sql.SQL("INSERT INTO {}.{} ({}) VALUES ({})").format(
                sql.Identifier(schema),
                sql.Identifier(table),
                sql.SQL(", ").join(sql.Identifier(col) for col in columns),
                sql.SQL(", ").join(sql.Placeholder() for _ in columns),
            )
            values_batch = [
                tuple(coerce_pg_value(row.get(col), col_types[col]) for col in columns)
                for row in records
            ]
            cur.executemany(insert_stmt, values_batch)
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database load failed for {schema}.{table}: {exc}",
        ) from exc
    finally:
        conn.close()

    return f"postgres://{conn_info['host']}:{conn_info.get('port') or 5432}/{conn_info['database']}/{schema}.{table}"


def execute_loading(
    source_def: Any,
    target: Any,
    loading_job: Any,
    graph: Any = None,
    target_def: Any = None,
    fallback_bytes: bytes | None = None,
) -> dict[str, Any]:
    """Execute or dispatch a loading job using local Core Python or cloud infrastructure."""
    size_bytes = (
        estimate_source_size(source_def.file_path)
        if source_def.data_source_type == "flat_files" and source_def.file_path
        else (len(fallback_bytes) if fallback_bytes is not None else None)
    )
    selected_infra = (
        recommend_loading_infra(size_bytes, loading_job.size_threshold_mb)
        if loading_job.infra_mode == "auto"
        else loading_job.infra_mode
    )

    if selected_infra == "local_python":
        if source_def.data_source_type != "flat_files":
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail=f"Local Core Python loading for '{source_def.data_source_type}' requires connector details.",
            )
        raw_bytes = (
            read_source_bytes(source_def.file_path)
            if source_def.file_path
            else fallback_bytes
        )
        if not raw_bytes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="No source file content found to load.",
            )
        _, records, note = parse_flat_file_records(raw_bytes, source_def.data_format)
        if note and not records:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=note)

        transformed = apply_field_mappings(
            records,
            getattr(graph, "field_mappings", None) if graph else None,
            source_id=source_def.id,
        )
        if target is not None and getattr(target, "rules", None):
            transformed = apply_basic_rules(transformed, target.rules)

        if target_def is not None and target_def.data_source_type == "rdbms":
            written_path = load_records_to_postgres(
                transformed,
                target_def,
                target_table_name=getattr(loading_job, "target_table_name", None),
                write_mode=loading_job.write_mode,
            )
        elif target is not None:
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
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Select a target database definition or transformation target.",
            )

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
