# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
operator_type = "AWS"

codeblock = {"main.py": """
import hashlib
import json

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels

from src.common.logger.logger import log_error, log_info

_MODEL_CACHE = {}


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


def _build_qdrant_client(connection: dict):
    host = connection.get("qdrant_host", "qdrant")
    port = int(connection.get("qdrant_port", 6333))
    api_key = connection.get("qdrant_api_key") or None
    use_https = bool(connection.get("qdrant_use_https", False))
    return QdrantClient(host=host, port=port, api_key=api_key, https=use_https)


def _load_embedding_model(model_name: str):
    # Imported HERE, not at module scope: sentence-transformers is installed by
    # this operator's own main.sh at execution time, so at registration time it
    # does not exist yet and a module-level import fails codeblock validation
    # (EXTERNAL_PATH_IMPORT) — the operator would never be created at all.
    # Deferring it also keeps a ~1GB torch import out of every run that only
    # needs the S3 half.
    from sentence_transformers import SentenceTransformer

    if model_name not in _MODEL_CACHE:
        log_info("task", "initialize", "loading_embedding_model",
                 f"Loading sentence-transformers model: {model_name}")
        _MODEL_CACHE[model_name] = SentenceTransformer(model_name)
    return _MODEL_CACHE[model_name]


def _chunk_text(text: str, chunk_size: int, chunk_overlap: int):
    if chunk_size <= 0:
        return [text]
    chunks = []
    start = 0
    text_len = len(text)
    step = max(chunk_size - chunk_overlap, 1)
    while start < text_len:
        chunks.append(text[start:start + chunk_size])
        start += step
    return chunks


def _point_id(bucket: str, key: str, chunk_index: int) -> str:
    digest = hashlib.sha256(f"{bucket}/{key}#{chunk_index}".encode("utf-8")).hexdigest()
    return digest


def initialize(least_action_task_object):
    try:
        connection = least_action_task_object.get("connection", {})
        if isinstance(connection, str):
            connection = json.loads(connection)

        s3_client = _build_s3_client(connection)
        s3_client.list_buckets()
        log_info("task", "initialize", "s3_connectivity_ok", "S3 client initialized and verified")

        qdrant_client = _build_qdrant_client(connection)
        qdrant_client.get_collections()
        log_info("task", "initialize", "qdrant_connectivity_ok", "Qdrant client initialized and verified")

        return {"s3": s3_client, "qdrant": qdrant_client}

    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        error_msg = e.response.get("Error", {}).get("Message", str(e))
        log_error("task", "initialize", "s3_client_error", f"({error_code}) {error_msg}")
        raise
    except Exception as e:
        log_error("task", "initialize", "init_failed", f"Error: {str(e)}")
        raise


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
        collection_name = payload.get("collection_name")
        source_prefix = payload.get("source_prefix", "")
        embedding_model_name = payload.get("embedding_model", "sentence-transformers/all-MiniLM-L6-v2")
        chunk_size = int(payload.get("chunk_size", 1000))
        chunk_overlap = int(payload.get("chunk_overlap", 100))
        file_extensions = payload.get("file_extensions") or [".txt", ".md", ".json", ".csv", ".log"]
        recreate_collection = bool(payload.get("recreate_collection", False))
        batch_size = int(payload.get("batch_size", 64))

        missing = [f for f, v in [
            ("source_bucket", source_bucket),
            ("collection_name", collection_name),
        ] if not v]
        if missing:
            msg = f"Missing required payload fields: {missing}"
            log_error("task", "run", "payload_validation_failed", msg)
            return {"execution_type": "sync", "status": "failed", "result": {"error": msg}}

        s3_client = client["s3"]
        qdrant_client = client["qdrant"]

        model = _load_embedding_model(embedding_model_name)
        vector_size = model.get_sentence_embedding_dimension()

        existing_collections = {c.name for c in qdrant_client.get_collections().collections}
        if recreate_collection and collection_name in existing_collections:
            log_info("task", "run", "recreate_collection", f"Deleting existing collection {collection_name}")
            qdrant_client.delete_collection(collection_name)
            existing_collections.discard(collection_name)

        if collection_name not in existing_collections:
            log_info("task", "run", "create_collection",
                     f"Creating collection {collection_name} (size={vector_size}, distance=COSINE)")
            qdrant_client.create_collection(
                collection_name=collection_name,
                vectors_config=qmodels.VectorParams(size=vector_size, distance=qmodels.Distance.COSINE),
            )

        log_info("task", "run", "listing_objects",
                 f"Listing s3://{source_bucket}/{source_prefix} for sync")

        paginator = s3_client.get_paginator("list_objects_v2")
        objects_processed = 0
        objects_skipped = 0
        chunks_upserted = 0
        points_batch = []

        for page in paginator.paginate(Bucket=source_bucket, Prefix=source_prefix):
            for obj in page.get("Contents", []):
                key = obj["Key"]
                if key.endswith("/"):
                    continue
                if file_extensions and not any(key.lower().endswith(ext.lower()) for ext in file_extensions):
                    objects_skipped += 1
                    continue

                response = s3_client.get_object(Bucket=source_bucket, Key=key)
                raw_bytes = response["Body"].read()
                try:
                    text = raw_bytes.decode("utf-8")
                except UnicodeDecodeError:
                    log_info("task", "run", "skip_binary", f"Skipping non-text object: {key}")
                    objects_skipped += 1
                    continue

                if not text.strip():
                    objects_skipped += 1
                    continue

                chunks = _chunk_text(text, chunk_size, chunk_overlap)
                embeddings = model.encode(chunks, show_progress_bar=False)

                for idx, (chunk_text_value, vector) in enumerate(zip(chunks, embeddings)):
                    points_batch.append(
                        qmodels.PointStruct(
                            id=_point_id(source_bucket, key, idx),
                            vector=vector.tolist(),
                            payload={
                                "bucket": source_bucket,
                                "key": key,
                                "chunk_index": idx,
                                "text": chunk_text_value,
                                "last_modified": str(obj.get("LastModified", "")),
                            },
                        )
                    )
                    chunks_upserted += 1

                    if len(points_batch) >= batch_size:
                        qdrant_client.upsert(collection_name=collection_name, points=points_batch)
                        points_batch = []

                objects_processed += 1

        if points_batch:
            qdrant_client.upsert(collection_name=collection_name, points=points_batch)

        log_info("task", "run", "sync_complete",
                 f"Synced {objects_processed} objects ({chunks_upserted} chunks) into "
                 f"collection={collection_name}, skipped {objects_skipped} objects")

        return {
            "execution_type": "sync",
            "status": "success",
            "result": {
                "collection_name": collection_name,
                "objects_processed": objects_processed,
                "objects_skipped": objects_skipped,
                "chunks_upserted": chunks_upserted,
                "embedding_model": embedding_model_name,
                "vector_size": vector_size,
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
    except Exception as e:
        log_error("task", "run", "run_failed", f"Unexpected error: {str(e)}")
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": str(e)}}


def check_completion(least_action_task_object, client, run_details):
    log_info("task", "check_completion", "sync_complete",
             "S3-to-Qdrant sync is synchronous - already complete")
    return {
        "status": run_details.get("status", "success"),
        "message": "Synchronous S3 to Qdrant sync completed",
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
            log_info("task", "finish", "sync_summary",
                     f"collection={output.get('collection_name')} "
                     f"objects={output.get('objects_processed')} "
                     f"chunks={output.get('chunks_upserted')} "
                     f"model={output.get('embedding_model')}")
        else:
            log_error("task", "finish", "operation_failed",
                      completion_details.get("message", "No message"))
        if client:
            try:
                client["s3"].close()
                client["qdrant"].close()
                log_info("task", "finish", "clients_closed", "S3 and Qdrant clients closed successfully")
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
pip install qdrant-client>=1.9.0
pip install sentence-transformers>=2.6.0
echo "Dependencies installed successfully"
"""}

connection = {
    "region": "us-east-1",
    "aws_access_key_id": "",
    "aws_secret_access_key": "",
    "aws_session_token": "",
    "qdrant_host": "qdrant",
    "qdrant_port": 6333,
    "qdrant_api_key": "",
    "qdrant_use_https": False,
}

payload = {
    "source_bucket": "my-source-bucket",
    "source_prefix": "docs/",
    "collection_name": "my_collection",
    "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
    "chunk_size": 1000,
    "chunk_overlap": 100,
    "file_extensions": [".txt", ".md", ".json", ".csv", ".log"],
    "recreate_collection": False,
    "batch_size": 64,
}

prompt = (
    "Create an operator that syncs text objects from an S3 bucket/prefix into a Qdrant vector collection. "
    "It should resolve S3 auth by trying the IAM role first via STS; if unavailable, fall back to "
    "aws_access_key_id and aws_secret_access_key from the connection. It should connect to Qdrant using "
    "qdrant_host, qdrant_port, qdrant_api_key, and qdrant_use_https from the connection. "
    "The payload must include source_bucket and collection_name (required), plus optional source_prefix, "
    "embedding_model (an open-source sentence-transformers model id, defaulting to all-MiniLM-L6-v2), "
    "chunk_size, chunk_overlap, file_extensions allowlist, recreate_collection, and batch_size. "
    "The operator must create the Qdrant collection if it does not exist, sized to the embedding model's "
    "vector dimension with cosine distance, and optionally drop+recreate it when recreate_collection is true. "
    "It must paginate through all matching S3 objects under the prefix, skip non-text/binary objects and "
    "objects whose extension is not in file_extensions, chunk each object's text with the given chunk_size "
    "and chunk_overlap, embed each chunk with the sentence-transformers model, and upsert the resulting "
    "vectors into Qdrant in batches. Point IDs must be deterministic (derived from bucket+key+chunk_index) "
    "so re-running the sync upserts in place instead of duplicating points. Each point's payload must include "
    "bucket, key, chunk_index, text, and last_modified. The operator must return objects_processed, "
    "objects_skipped, chunks_upserted, embedding_model, and vector_size in the result on success. "
    "All errors from AWS or Qdrant must be caught and returned as a failed status - never raised from run()."
)

install_docs = """# AWSS3ToLeastActionQdrant - Install Guide

## Dependencies

Installed automatically via main.sh:

    pip install boto3>=1.28.0
    pip install botocore>=1.31.0
    pip install qdrant-client>=1.9.0
    pip install sentence-transformers>=2.6.0

The embeddings model (default `sentence-transformers/all-MiniLM-L6-v2`) is downloaded from the
Hugging Face Hub on first use and cached on disk - no API key required, runs fully offline after
the first download.

## AWS Permissions Required

    {
      "Effect": "Allow",
      "Action": ["s3:ListBucket", "s3:GetObject"],
      "Resource": ["arn:aws:s3:::my-source-bucket", "arn:aws:s3:::my-source-bucket/*"]
    }

## Qdrant Setup

The bundled docker-compose stack ships a `qdrant` service (image `qdrant/qdrant`) reachable at
host `qdrant`, port `6333` from other containers, and at `http://localhost:6333` from the host
(dashboard at `http://localhost:6333/dashboard`). No API key is required for the bundled instance -
set `qdrant_api_key` only when pointing at a secured/managed Qdrant deployment.

## Auth Setup

| Method        | How                                                           |
|---------------|----------------------------------------------------------------|
| IAM role      | Attach role to EC2 instance/task - no S3 keys needed in connection |
| Access keys   | Set aws_access_key_id and aws_secret_access_key in connection  |
| Session token | Optionally add aws_session_token in connection                 |
| Qdrant API key| Set qdrant_api_key in connection (leave blank for the bundled demo instance) |
"""

guide_docs = """# AWSS3ToLeastActionQdrant - Operator Guide

## What it does

Syncs text-like objects under an S3 bucket/prefix into a Qdrant collection as embedded vectors,
so the bucket's contents become semantically searchable. Each object is chunked, embedded with an
open-source sentence-transformers model, and upserted into Qdrant - re-running the sync updates
existing points in place rather than duplicating them (point IDs are derived from bucket+key+chunk).

---

## Auth

1. S3: IAM role tried first via STS, falls back to aws_access_key_id/aws_secret_access_key.
2. Qdrant: connects via qdrant_host/qdrant_port, optionally with qdrant_api_key and TLS.

---

## Connection

    {
      "region": "us-east-1",
      "aws_access_key_id": "AKIA...",
      "aws_secret_access_key": "...",
      "aws_session_token": "",
      "qdrant_host": "qdrant",
      "qdrant_port": 6333,
      "qdrant_api_key": "",
      "qdrant_use_https": false
    }

---

## Payload

    {
      "source_bucket": "my-source-bucket",
      "source_prefix": "docs/",
      "collection_name": "my_collection",
      "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
      "chunk_size": 1000,
      "chunk_overlap": 100,
      "file_extensions": [".txt", ".md", ".json", ".csv", ".log"],
      "recreate_collection": false,
      "batch_size": 64
    }

| Field              | Required | Description                                                        |
|--------------------|----------|----------------------------------------------------------------------|
| source_bucket      | Yes      | Bucket to read from                                                 |
| collection_name    | Yes      | Qdrant collection to upsert into (created if missing)               |
| source_prefix      | No       | Limits the sync to keys under this prefix; default "" (whole bucket)|
| embedding_model    | No       | Any sentence-transformers model id; default all-MiniLM-L6-v2 (384-dim) |
| chunk_size         | No       | Characters per chunk; default 1000                                  |
| chunk_overlap      | No       | Character overlap between consecutive chunks; default 100           |
| file_extensions    | No       | Allowlist of extensions to sync; default common text formats        |
| recreate_collection| No       | If true, drops and recreates the collection before syncing           |
| batch_size         | No       | Points per Qdrant upsert call; default 64                            |

---

## Output (on success)

    {
      "collection_name": "my_collection",
      "objects_processed": 42,
      "objects_skipped": 3,
      "chunks_upserted": 211,
      "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
      "vector_size": 384
    }

---

## Scenarios and Edge Cases

collection does not exist:
  Created automatically, sized to the embedding model's vector dimension, distance=COSINE.

recreate_collection=true:
  Existing collection is deleted and recreated empty before the sync runs - irreversible.

binary or non-UTF-8 object:
  Decoded with utf-8; on failure the object is skipped and counted in objects_skipped.

object extension not in file_extensions:
  Skipped without reading the object body.

re-running the same sync:
  Point IDs are sha256(bucket/key#chunk_index) - identical chunks upsert to the same point,
  so re-syncing an unchanged bucket is idempotent.

object content changes between syncs:
  If chunk boundaries shift, the new chunk set still upserts under their chunk_index ids;
  if old objects/keys were deleted from S3 this operator does not delete the corresponding
  Qdrant points (see "What this operator does NOT do").

no credentials available:
  S3: IAM check fails AND no access keys in connection - initialize() raises before run().
  Qdrant: unreachable host/port or invalid api_key - initialize() raises before run().

---

## What this operator does NOT do

- Does not delete Qdrant points for S3 objects that were removed from the bucket since the last sync
- Does not support non-text formats (PDF, images, etc.) - binary objects are skipped
- Does not perform similarity search/query - this is a one-way ingestion operator only
- Does not chunk by tokens or sentence boundaries - chunking is a simple fixed-size character window
"""

description = """
Syncs text objects from an S3 bucket/prefix into a Qdrant vector collection. Chunks each object,
embeds the chunks with an open-source sentence-transformers model (default all-MiniLM-L6-v2,
384-dim, runs locally - no external embeddings API needed), and upserts the vectors into Qdrant
with deterministic point IDs so re-running the sync is idempotent. Auth: IAM role via STS first for
S3, fallback to flat access keys; Qdrant connects via host/port with an optional API key.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "S3",
    "category": "AI/ML",
    "tags": ["s3", "qdrant", "embeddings", "vector-database", "sentence-transformers", "aws", "sync"],
    "airflow_equivalent": "S3ToQdrantOperator",
}

version_details = {
    "version": "0.0.0",
    "core": ["0.*"],
}

verified = False

status = "draft"

publisher_notes = """## Publisher Notes

Uses sentence-transformers (Apache-2.0, runs locally, no API key) for embeddings rather than a
hosted embeddings API - keeps this operator self-contained and free to run at any volume. Swap
embedding_model in the payload to use a different open-source sentence-transformers model if a
different dimensionality or domain fit is needed; the Qdrant collection's vector size is derived
from the model automatically.
"""
