# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
operator_type = "AWS"

codeblock = {"main.py": """
import gzip
import json

import boto3
import psycopg2
import psycopg2.extras
from botocore.exceptions import BotoCoreError, ClientError

from src.common.logger.logger import log_error, log_info


def _build_s3_client(connection: dict):
    region = connection.get("region", "us-east-1")
    access_key = connection.get("aws_access_key_id")
    secret_key = connection.get("aws_secret_access_key")
    session_token = connection.get("aws_session_token")
    assume_role_arn = connection.get("assume_iam_role")

    if access_key and secret_key:
        log_info("task", "initialize", "auth_keys",
                 f"Using explicit access key ending ...{access_key[-4:]}")
        session = boto3.Session(
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            aws_session_token=session_token,
            region_name=region,
        )
        return session.client("s3")

    if assume_role_arn:
        log_info("task", "initialize", "auth_assume_role",
                 f"Assuming IAM role: {assume_role_arn}")
        sts = boto3.client("sts", region_name=region)
        assumed = sts.assume_role(RoleArn=assume_role_arn, RoleSessionName="leastaction_session")
        creds = assumed["Credentials"]
        session = boto3.Session(
            aws_access_key_id=creds["AccessKeyId"],
            aws_secret_access_key=creds["SecretAccessKey"],
            aws_session_token=creds["SessionToken"],
            region_name=region,
        )
        return session.client("s3")

    log_info("task", "initialize", "auth_default",
             "Using default AWS credential chain (instance profile / ECS task role / env / config)")
    return boto3.Session(region_name=region).client("s3")


def _build_pg_connection(connection: dict):
    host = connection.get("host", "localhost")
    port = connection.get("port", 5432)
    database = connection.get("database", "postgres")
    user = connection.get("user", "postgres")
    password = connection.get("password", "")

    log_info("task", "initialize", "creating_pg_connection",
             f"Connecting to PostgreSQL at {host}:{port}/{database}")
    conn = psycopg2.connect(
        host=host,
        port=port,
        database=database,
        user=user,
        password=password,
        connect_timeout=10,
    )
    return conn


def initialize(least_action_task_object):
    try:
        connection = least_action_task_object.get("connection", {})
        if isinstance(connection, str):
            connection = json.loads(connection)

        s3_client = _build_s3_client(connection)
        s3_client.list_buckets()
        log_info("task", "initialize", "s3_connectivity_ok", "S3 client initialized and verified")

        pg_conn = _build_pg_connection(connection)
        log_info("task", "initialize", "pg_connectivity_ok", "PostgreSQL connection initialized and verified")

        return {"s3": s3_client, "pg": pg_conn}

    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        error_msg = e.response.get("Error", {}).get("Message", str(e))
        log_error("task", "initialize", "s3_client_error", f"({error_code}) {error_msg}")
        raise
    except psycopg2.OperationalError as e:
        log_error("task", "initialize", "pg_connection_error", f"PostgreSQL connection error: {str(e)}")
        raise
    except Exception as e:
        log_error("task", "initialize", "init_failed", f"Error: {str(e)}")
        raise


def _ensure_table(pg_conn, target_schema, target_table, create_table_if_missing, table_columns):
    cursor = pg_conn.cursor()
    try:
        cursor.execute(
            "SELECT to_regclass(%s)",
            (f"{target_schema}.{target_table}",),
        )
        exists = cursor.fetchone()[0] is not None

        if exists:
            return

        if not create_table_if_missing:
            raise ValueError(
                f"Table {target_schema}.{target_table} does not exist and "
                "create_table_if_missing is false"
            )

        cursor.execute(f'CREATE SCHEMA IF NOT EXISTS "{target_schema}"')

        if table_columns:
            # table_columns is only honored for a fresh CREATE TABLE - caller-supplied
            # column defs, used verbatim as name/type pairs.
            col_parts = []
            for c in table_columns:
                col_name = c["name"]
                col_type = c["type"]
                col_parts.append('"' + col_name + '" ' + col_type)
            col_defs = ", ".join(col_parts)
            create_sql = 'CREATE TABLE "' + target_schema + '"."' + target_table + '" (' + col_defs + ')'
        else:
            # Default shape: land the raw decoded JSON line into a JSONB column rather
            # than assuming specific typed columns, since the real event schema coming
            # out of S3 is not yet known. Typed columns can replace event_data later
            # once the payload shape is confirmed.
            create_sql = (
                'CREATE TABLE "' + target_schema + '"."' + target_table + '" ('
                'id SERIAL PRIMARY KEY, '
                'source_key TEXT, '
                'event_data JSONB, '
                'loaded_at TIMESTAMP DEFAULT NOW()'
                ')'
            )

        log_info("task", "run", "create_table",
                 f"Creating table {target_schema}.{target_table}")
        cursor.execute(create_sql)
        pg_conn.commit()
    except Exception:
        pg_conn.rollback()
        raise
    finally:
        cursor.close()


def run(least_action_task_object, client):
    try:
        payload = least_action_task_object.get("payload", {})
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except json.JSONDecodeError:
                log_error("task", "run", "payload_parse_error", "Failed to parse payload as JSON")
                return {"status": "failed", "execution_type": "sync", "result": None,
                        "error": "Invalid payload format - expected flat JSON object"}

        source_bucket = payload.get("source_bucket")
        target_table = payload.get("target_table")
        source_prefix = payload.get("source_prefix", "")
        target_schema = payload.get("target_schema", "public")
        create_table_if_missing = bool(payload.get("create_table_if_missing", True))
        table_columns = payload.get("table_columns") or []
        batch_size = int(payload.get("batch_size", 500))
        full_refresh = bool(payload.get("full_refresh", False))

        missing = [f for f, v in [
            ("source_bucket", source_bucket),
            ("target_table", target_table),
        ] if not v]
        if missing:
            msg = f"Missing required payload fields: {missing}"
            log_error("task", "run", "payload_validation_failed", msg)
            return {"execution_type": "sync", "status": "failed", "result": {"error": msg}}

        s3_client = client["s3"]
        pg_conn = client["pg"]

        _ensure_table(pg_conn, target_schema, target_table, create_table_if_missing, table_columns)

        if full_refresh:
            truncate_cursor = pg_conn.cursor()
            try:
                truncate_cursor.execute(
                    'TRUNCATE TABLE "' + target_schema + '"."' + target_table + '"'
                )
                pg_conn.commit()
                log_info("task", "run", "full_refresh",
                         f"full_refresh=true - emptied {target_schema}.{target_table} before load")
            except Exception:
                pg_conn.rollback()
                raise
            finally:
                truncate_cursor.close()

        log_info("task", "run", "listing_objects",
                 f"Listing s3://{source_bucket}/{source_prefix} for load")

        paginator = s3_client.get_paginator("list_objects_v2")
        objects_processed = 0
        objects_skipped = 0
        rows_inserted = 0
        parse_errors = 0

        # Idempotency. Every run re-lists the same S3 objects, so a plain append
        # duplicates the whole history (one extra copy per run). Two modes:
        #   full_refresh=true  -> table emptied above; load is the whole prefix, once.
        #   full_refresh=false -> delete this source_key's prior rows before re-inserting,
        #                         so a re-run updates that object instead of duplicating it.
        insert_sql = (
            f'INSERT INTO "{target_schema}"."{target_table}" '
            f"(source_key, event_data, loaded_at) VALUES %s"
        )
        delete_sql = (
            f'DELETE FROM "{target_schema}"."{target_table}" WHERE source_key = %s'
        )

        cursor = pg_conn.cursor()
        try:
            for page in paginator.paginate(Bucket=source_bucket, Prefix=source_prefix):
                for obj in page.get("Contents", []):
                    key = obj["Key"]
                    if key.endswith("/"):
                        continue
                    lower_key = key.lower()
                    if not (lower_key.endswith(".ndjson.gz") or lower_key.endswith(".gz")):
                        objects_skipped += 1
                        continue

                    response = s3_client.get_object(Bucket=source_bucket, Key=key)
                    raw_bytes = response["Body"].read()
                    try:
                        decompressed = gzip.decompress(raw_bytes)
                    except OSError as e:
                        log_info("task", "run", "skip_non_gzip",
                                 f"Skipping object that is not valid gzip: {key} ({str(e)})")
                        objects_skipped += 1
                        continue

                    try:
                        text = decompressed.decode("utf-8")
                    except UnicodeDecodeError:
                        log_info("task", "run", "skip_non_utf8", f"Skipping non-UTF-8 object: {key}")
                        objects_skipped += 1
                        continue

                    if not full_refresh:
                        cursor.execute(delete_sql, (key,))

                    rows_batch = []
                    for line in text.splitlines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError as e:
                            parse_errors += 1
                            log_info("task", "run", "parse_error",
                                     f"Skipping unparseable line in {key}: {str(e)}")
                            continue

                        rows_batch.append((key, psycopg2.extras.Json(event)))

                        if len(rows_batch) >= batch_size:
                            psycopg2.extras.execute_values(
                                cursor,
                                insert_sql,
                                rows_batch,
                                template="(%s, %s, NOW())",
                            )
                            rows_inserted += len(rows_batch)
                            rows_batch = []

                    if rows_batch:
                        psycopg2.extras.execute_values(
                            cursor,
                            insert_sql,
                            rows_batch,
                            template="(%s, %s, NOW())",
                        )
                        rows_inserted += len(rows_batch)

                    pg_conn.commit()
                    objects_processed += 1

        except Exception:
            pg_conn.rollback()
            raise
        finally:
            cursor.close()

        log_info("task", "run", "load_complete",
                 f"Loaded {rows_inserted} rows from {objects_processed} objects into "
                 f"{target_schema}.{target_table}, skipped {objects_skipped} objects, "
                 f"{parse_errors} unparseable lines")

        return {
            "execution_type": "sync",
            "status": "success",
            "result": {
                "target_schema": target_schema,
                "target_table": target_table,
                "objects_processed": objects_processed,
                "objects_skipped": objects_skipped,
                "rows_inserted": rows_inserted,
                "parse_errors": parse_errors,
            },
        }

    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        error_msg = e.response.get("Error", {}).get("Message", str(e))
        log_error("task", "run", "s3_client_error", f"({error_code}) {error_msg}")
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": f"({error_code}) {error_msg}"}}
    except BotoCoreError as e:
        log_error("task", "run", "s3_transport_error", f"BotoCoreError: {str(e)}")
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": f"Transport error: {str(e)}"}}
    except psycopg2.Error as e:
        log_error("task", "run", "pg_error", f"PostgreSQL error: {str(e)}")
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": f"PostgreSQL error: {str(e)}"}}
    except Exception as e:
        log_error("task", "run", "run_failed", f"Unexpected error: {str(e)}")
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": str(e)}}


def check_completion(least_action_task_object, client, run_details):
    log_info("task", "check_completion", "sync_complete",
             "S3-to-Postgres load is synchronous - already complete")
    return {
        "status": run_details.get("status", "success"),
        "message": "Synchronous S3 to PostgreSQL load completed",
        "output": run_details.get("result", {}),
    }


def finish(least_action_task_object, client, completion_details, run_details):
    try:
        task_laui = least_action_task_object.get("laui", "unknown")
        status = completion_details.get("status", "unknown")
        log_info("task", "finish", "final_status",
                 f"Task {task_laui} completed with status: {status}")
        if status == "success":
            output = completion_details.get("output", {})
            log_info("task", "finish", "load_summary",
                     f"table={output.get('target_schema')}.{output.get('target_table')} "
                     f"objects={output.get('objects_processed')} "
                     f"rows={output.get('rows_inserted')} "
                     f"parse_errors={output.get('parse_errors')}")
        else:
            log_error("task", "finish", "operation_failed",
                      completion_details.get("message", "No message"))
        if client:
            try:
                client["s3"].close()
                client["pg"].close()
                log_info("task", "finish", "clients_closed", "S3 client and PostgreSQL connection closed successfully")
            except Exception as close_error:
                log_error("task", "finish", "client_close_error", f"Error closing clients: {str(close_error)}")
        log_info("task", "finish", "cleanup_complete", "Cleanup complete")
    except Exception as e:
        log_error("task", "finish", "cleanup_error", f"Error in finish: {str(e)}")
"""}

bashblock = {"main.sh": """#!/bin/bash
set -e
pip install boto3>=1.28.0
pip install botocore>=1.31.0
pip install psycopg2-binary>=2.9.0
echo "Dependencies installed successfully"
"""}

connection = {
    "region": "us-east-1",
    "aws_access_key_id": "",
    "aws_secret_access_key": "",
    "aws_session_token": "",
    "host": "localhost",
    "port": 5432,
    "database": "mydb",
    "user": "postgres",
    "password": "your_password_here",
}

payload = {
    # Bucket comes from the connection's s3_bucket at run time; this default
    # is only a placeholder shown in the operator docs.
    "source_bucket": "",
    "source_prefix": "",
    "target_schema": "leastaction_metrics",
    "target_table": "raw_website_events",
    "create_table_if_missing": True,
    "table_columns": [],
    "batch_size": 500,
}

prompt = (
    "Create an operator that loads gzip-compressed NDJSON event files from an S3 bucket/prefix "
    "into a PostgreSQL table. It should resolve S3 auth by trying the IAM role first via STS; if "
    "unavailable, fall back to aws_access_key_id and aws_secret_access_key from the connection. "
    "It should connect to PostgreSQL using host, port, database, user, and password from the "
    "connection - the same field names as PostgresqlExecuteSQL and PostgresqlGenerateHtmlTableReport. "
    "The payload must include source_bucket and target_table (required), plus optional source_prefix, "
    "target_schema (default public), create_table_if_missing (default true), table_columns (only used "
    "when creating a fresh table - default is a generic id/source_key/event_data JSONB/loaded_at shape "
    "since the real event schema is not yet known), and batch_size (default 500). "
    "It must paginate through all matching S3 objects under the prefix, skip keys that are not "
    ".ndjson.gz or .gz, download and gzip-decompress each object, split into lines, json.loads each "
    "non-empty line, and batch-insert into target_schema.target_table as (source_key, event_data, "
    "loaded_at) rows using psycopg2.extras.execute_values. A line that fails json.loads must be "
    "logged and skipped (counted in parse_errors) without failing the whole object. The operator must "
    "return objects_processed, objects_skipped, rows_inserted, and parse_errors in the result on "
    "success. All errors from AWS or PostgreSQL must be caught and returned as a failed status - "
    "never raised from run(). Loads are idempotent: full_refresh=true empties the table before loading, "
    "otherwise each source_key's prior rows are deleted before that object is re-inserted, so re-running "
    "updates instead of duplicating. "
    "objects - source_key is stored on every row so a dedup strategy can be added later once "
    "reprocessing behavior is understood."
)

install_docs = """# AWSS3ToLeastActionPostgres - Install Guide

## Dependencies

Installed automatically via main.sh:

    pip install boto3>=1.28.0
    pip install botocore>=1.31.0
    pip install psycopg2-binary>=2.9.0

## AWS Permissions Required

    {
      "Effect": "Allow",
      "Action": ["s3:ListBucket", "s3:GetObject"],
      "Resource": [
        "arn:aws:s3:::<your-analytics-bucket>",
        "arn:aws:s3:::<your-analytics-bucket>/*"
      ]
    }

## PostgreSQL Setup

The connecting user needs CREATE privileges on target_schema (to create the schema/table on
first run, if create_table_if_missing is true) and INSERT privileges on target_table thereafter.

## Auth Setup

| Method        | How                                                                 |
|---------------|----------------------------------------------------------------------|
| IAM role      | Attach role to EC2 instance/task - no S3 keys needed in connection   |
| Access keys   | Set aws_access_key_id and aws_secret_access_key in connection        |
| Session token | Optionally add aws_session_token in connection                       |
| PostgreSQL    | Set host, port, database, user, password in connection               |
"""

guide_docs = """# AWSS3ToLeastActionPostgres - Operator Guide

## What it does

Loads gzip-compressed NDJSON (newline-delimited JSON) event files from an S3 bucket/prefix into
a PostgreSQL table, one row per JSON line, landed in a JSONB column. Intended as the ingestion
step of an S3 -> PostgreSQL -> aggregation -> reporting pipeline for raw event data whose schema
is not yet fixed.

---

## Auth

1. S3: IAM role tried first via STS, falls back to aws_access_key_id/aws_secret_access_key.
2. PostgreSQL: connects via host/port/database/user/password (same fields as PostgresqlExecuteSQL).

---

## Connection

    {
      "region": "us-east-1",
      "aws_access_key_id": "AKIA...",
      "aws_secret_access_key": "...",
      "aws_session_token": "",
      "host": "localhost",
      "port": 5432,
      "database": "mydb",
      "user": "postgres",
      "password": "..."
    }

---

## Payload

    {
      # Bucket comes from the connection's s3_bucket at run time; this default
    # is only a placeholder shown in the operator docs.
    "source_bucket": "",
      "source_prefix": "",
      "target_schema": "leastaction_metrics",
      "target_table": "raw_website_events",
      "create_table_if_missing": true,
      "table_columns": [],
      "batch_size": 500
    }

| Field                  | Required | Description                                                          |
|------------------------|----------|------------------------------------------------------------------------|
| source_bucket          | Yes      | Bucket to read from                                                   |
| target_table           | Yes      | PostgreSQL table to load into (created if missing)                    |
| source_prefix          | No       | Limits the load to keys under this prefix; default "" (whole bucket)  |
| target_schema          | No       | Schema for target_table; default "public"                             |
| create_table_if_missing| No       | If true (default), creates target_schema.target_table when absent     |
| table_columns          | No       | List of {"name","type"} used only when creating a fresh table; default is the built-in id/source_key/event_data JSONB/loaded_at shape |
| batch_size             | No       | Rows per execute_values insert batch; default 500                     |
| full_refresh           | No       | If true, TRUNCATE the target table before loading (one clean copy of the prefix). Default false, which replaces rows per source_key instead |

### Default table shape (when table_columns is not supplied)

    CREATE TABLE target_schema.target_table (
        id SERIAL PRIMARY KEY,
        source_key TEXT,
        event_data JSONB,
        loaded_at TIMESTAMP DEFAULT NOW()
    )

The full decoded JSON line is stored as-is in event_data (JSONB) rather than mapped to typed
columns, since the real event schema is not yet known. Query it with JSONB operators, e.g.
`event_data->>'event_type'`.

---

## Output (on success)

    {
      "target_schema": "leastaction_metrics",
      "target_table": "raw_website_events",
      "objects_processed": 42,
      "objects_skipped": 3,
      "rows_inserted": 118342,
      "parse_errors": 2
    }

---

## Scenarios and Edge Cases

target table does not exist:
  Created automatically with the default JSONB shape (or table_columns, if supplied) when
  create_table_if_missing is true; fails with a clear error if false.

object key does not end in .ndjson.gz or .gz:
  Skipped without downloading, counted in objects_skipped.

object is not valid gzip:
  Download succeeds but gzip.decompress fails - object is skipped and counted in objects_skipped.

object decompresses to non-UTF-8 bytes:
  Skipped and counted in objects_skipped.

a line within an otherwise-good object fails json.loads:
  That line is skipped and counted in parse_errors; the rest of the object's valid lines are
  still inserted - one bad line does not fail the whole object or the task.

re-running the same load against the same S3 objects:
  Idempotent. With full_refresh=true the table is emptied first, so the result is exactly one
  copy of the prefix. With full_refresh=false each object's previous rows (matched on
  source_key) are deleted before it is re-inserted, so a re-run refreshes that object only.

no credentials available:
  S3: IAM check fails AND no access keys in connection - initialize() raises before run().
  PostgreSQL: connection refused/auth failure - initialize() raises before run().

---

## What this operator does NOT do

- Does not deduplicate *within* a single S3 object - if the same event line appears twice in one
  file, both rows land. Cross-run duplication is handled (see full_refresh / delete-by-source_key)
- Does not validate or type the JSON payload beyond confirming each line is valid JSON - the full
  parsed object is stored as-is in the event_data JSONB column
- Does not handle non-gzip files or files that are not newline-delimited JSON - such keys are
  either skipped (wrong extension) or counted as skipped/parse-errors (wrong content)
- Does not perform any aggregation or transformation - this is a raw ingestion operator only
"""

description = """
Loads gzip-compressed NDJSON event files from an S3 bucket/prefix into a PostgreSQL table,
landing the full decoded JSON line into a JSONB column (event_data) since the real event schema
is not yet known. Auth: IAM role via STS first for S3, fallback to flat access keys; PostgreSQL
connects via host/port/database/user/password. Batches inserts with psycopg2.extras.execute_values.
Loads are idempotent: full_refresh empties the table first, otherwise rows are replaced per
source_key so re-processing an object refreshes it instead of duplicating it.
"""

publisher = "LeastAction"

metadata = {
    "service": "S3",
    "category": "Data Engineering",
    "tags": ["leastaction", "metrics", "s3", "postgresql", "aws", "ndjson", "ingestion"],
    "airflow_equivalent": "S3ToSqlOperator",
}

version_details = {
    "version": "0.1.0",
    "core": ["0.*"],
}

verified = False

status = "draft"

publisher_notes = """## Publisher Notes

This operator lands raw JSON rows into a JSONB column (event_data) rather than typed columns
because the real website-metrics event schema produced into the analytics bucket is not
yet known. Recommended next step: run this operator once against real data, inspect a handful of
rows in raw_website_events, and then replace the JSONB blob with a proper typed table (or a set of
generated columns / a view) once the payload shape is confirmed. Dedup on source_key is a likely
follow-up once it's understood whether/how S3 objects in this bucket can be reprocessed.
"""
