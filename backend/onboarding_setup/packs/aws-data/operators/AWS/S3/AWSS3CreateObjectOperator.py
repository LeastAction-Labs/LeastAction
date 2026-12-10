# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
operator_type = "AWS"

codeblock = {"main.py": """import json
import base64
import boto3
import urllib.request
import urllib.error
from botocore.exceptions import ClientError, BotoCoreError
from src.common.logger.logger import log_info, log_error


def _build_s3_client(connection: dict):
    region = connection.get("region", "us-east-1")
    access_key = connection.get("aws_access_key_id")
    secret_key = connection.get("aws_secret_access_key")
    session_token = connection.get("aws_session_token")
    assume_role_arn = connection.get("assume_iam_role")

    # Case 1: Explicit credentials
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

    # Case 2: Assume IAM role via STS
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

    # Case 3: Default credential chain (EC2 instance profile, ECS task role, env vars, ~/.aws)
    log_info("task", "initialize", "auth_default",
             "Using default AWS credential chain (instance profile / ECS task role / env / config)")
    return boto3.Session(region_name=region).client("s3")


def initialize(least_action_task_object):
    try:
        connection = least_action_task_object.get("connection", {})
        if isinstance(connection, str):
            connection = json.loads(connection)

        log_info("task", "initialize", "building_client",
                 f"region={connection.get('region', 'us-east-1')}")

        client = _build_s3_client(connection)
        client.list_buckets()
        log_info("task", "initialize", "connectivity_ok", "S3 client initialized and verified")
        return client

    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        error_msg = e.response.get("Error", {}).get("Message", str(e))
        log_error("task", "initialize", "client_error", f"({error_code}) {error_msg}")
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
                        "error": "Invalid payload format — expected flat JSON object"}

        bucket = payload.get("bucket")
        key = payload.get("key")
        content = payload.get("content")
        source_url = payload.get("source_url")
        encoding = payload.get("encoding", "utf-8")  # utf-8 or base64
        content_type = payload.get("content_type", "application/octet-stream")
        metadata = payload.get("metadata", {})
        acl = payload.get("acl")

        missing = [f for f, v in [("bucket", bucket), ("key", key)] if not v]
        if missing:
            msg = f"Missing required payload fields: {missing}"
            log_error("task", "run", "payload_validation_failed", msg)
            return {"execution_type": "sync", "status": "failed", "result": {"error": msg}}

        if not source_url and not content and content != "":
            msg = "Missing required payload field: either content or source_url must be provided"
            log_error("task", "run", "payload_validation_failed", msg)
            return {"execution_type": "sync", "status": "failed", "result": {"error": msg}}

        # Resolve body bytes
        if source_url:
            log_info("task", "run", "fetching_source", f"Streaming content from source_url into s3://{bucket}/{key}")
            with urllib.request.urlopen(source_url) as response:
                body = response.read()
            log_info("task", "run", "source_fetched", f"Fetched {len(body)} bytes from source_url")
        elif encoding == "base64":
            body = base64.b64decode(content)
            log_info("task", "run", "encoding", "Decoded content from base64")
        else:
            body = content.encode(encoding) if isinstance(content, str) else content
            log_info("task", "run", "encoding", f"Encoded content as {encoding}")

        put_kwargs = {
            "Bucket": bucket,
            "Key": key,
            "Body": body,
            "ContentType": content_type,
        }
        if metadata:
            put_kwargs["Metadata"] = {str(k): str(v) for k, v in metadata.items()}
        if acl:
            put_kwargs["ACL"] = acl

        log_info("task", "run", "put_object_start",
                 f"Uploading {len(body)} bytes to s3://{bucket}/{key} "
                 f"(content_type={content_type})")

        response = client.put_object(**put_kwargs)
        etag = response.get("ETag", "").strip('"')

        log_info("task", "run", "put_object_success",
                 f"Uploaded to s3://{bucket}/{key}, ETag={etag}")

        return {
            "execution_type": "sync",
            "status": "success",
            "result": {
                "bucket": bucket,
                "key": key,
                "etag": etag,
                "bytes_written": len(body),
                "content_type": content_type
            }
        }

    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        error_msg = e.response.get("Error", {}).get("Message", str(e))
        log_error("task", "run", "put_object_failed", f"({error_code}) {error_msg}")
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": f"({error_code}) {error_msg}"}}
    except BotoCoreError as e:
        log_error("task", "run", "transport_error", f"BotoCoreError: {str(e)}")
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": f"Transport error: {str(e)}"}}
    except urllib.error.URLError as e:
        log_error("task", "run", "source_fetch_failed", f"Failed to fetch source_url: {str(e)}")
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": f"Failed to fetch source_url: {str(e)}"}}
    except Exception as e:
        log_error("task", "run", "run_failed", f"Unexpected error: {str(e)}")
        return {"execution_type": "sync", "status": "failed", "result": {"error": str(e)}}


def check_completion(least_action_task_object, client, run_details):
    log_info("task", "check_completion", "sync_complete",
             "S3 create object is synchronous - already complete")
    return {
        "status": run_details.get("status", "success"),
        "message": "Synchronous S3 operation completed",
        "output": run_details.get("result", {})
    }


def finish(least_action_task_object, client, completion_details, run_details):
    try:
        task_laui = least_action_task_object.get("laui", "unknown")
        status = completion_details.get("status", "unknown")
        log_info("task", "finish", "final_status",
                 f"Task {task_laui} completed with status: {status}")
        if status == "success":
            output = completion_details.get("output", {})
            log_info("task", "finish", "summary",
                     f"s3://{output.get('bucket')}/{output.get('key')} | "
                     f"{output.get('bytes_written')} bytes | ETag={output.get('etag')}")
        else:
            log_error("task", "finish", "operation_failed",
                      completion_details.get("message", "No message"))
        if client:
            try:
                client.close()
                log_info("task", "finish", "client_closed", "S3 boto3 client closed successfully")
            except Exception as close_error:
                log_error("task", "finish", "client_close_error", f"Error closing client: {str(close_error)}")
        log_info("task", "finish", "cleanup_complete", "Cleanup complete")
    except Exception as e:
        log_error("task", "finish", "cleanup_error", f"Error in finish: {str(e)}")
"""}

bashblock = {"main.sh": """#!/bin/bash
set -e
pip install boto3>=1.28.0
pip install botocore>=1.31.0
echo "Dependencies installed successfully"
"""}

connection = {"region": "us-east-1"}

payload = '{"bucket": "my-bucket", "key": "data/hello.txt", "content": "Hello, World!", "encoding": "utf-8", "content_type": "text/plain"}'

prompt = (
    "Upload an object to S3 using put_object. Required payload: bucket, key, and either content "
    "or source_url. Optional: encoding (utf-8 or base64, default utf-8; ignored if source_url is set), "
    "content_type (default application/octet-stream), metadata (dict), acl (string). "
    "If source_url is set, stream the object body from that URL (e.g. a pre-signed URL) instead of "
    "carrying bytes through the payload — preferred for anything beyond small inline content. "
    "If encoding=base64, base64-decode content before uploading. "
    "Auth: IAM role first via STS, fallback to access keys from connection. "
    "Return bucket, key, etag, bytes_written, and content_type on success."
)

install_docs = """# AWSS3CreateObject — Install Guide

## Dependencies

Installed automatically via main.sh:

    pip install boto3>=1.28.0
    pip install botocore>=1.31.0

## AWS Permissions Required

    {
      "Effect": "Allow",
      "Action": ["s3:PutObject"],
      "Resource": ["arn:aws:s3:::your-bucket/*"]
    }

## Auth Setup

| Method        | How                                                           |
|---------------|---------------------------------------------------------------|
| IAM role      | Attach role to EC2 instance — no keys needed in connection    |
| Access keys   | Set aws_access_key_id and aws_secret_access_key in connection |
"""

guide_docs = """# AWSS3CreateObject — Operator Guide

## What it does

Creates or uploads an object to an S3 bucket using put_object. Content can be provided two ways:
inline (a UTF-8 string or base64-encoded bytes carried in the payload), or by reference via
source_url — a pre-signed URL (or any HTTPS URL) the operator streams the body from, so the
bytes never transit through the payload catalog item. Prefer source_url for anything beyond
small test content; inline content is best kept to small files given payload item size limits.
Supports optional ContentType, user-defined metadata, and ACL.

---

## Auth

| Priority | Method |
|---|---|
| 1st | IAM role — tried via STS. No keys needed in connection. |
| 2nd | aws_access_key_id + aws_secret_access_key from connection |

---

## Connection

Minimum (IAM role):

    {"region": "us-east-1"}

Sample with access keys:

    {
      "region": "us-east-1",
      "aws_access_key_id": "AKIA...",
      "aws_secret_access_key": "...",
      "aws_session_token": "..."
    }

---

## Payload

Inline content (small files):

    {
      "bucket":       "my-bucket",
      "key":          "data/hello.txt",
      "content":      "Hello, World!",
      "encoding":     "utf-8",
      "content_type": "text/plain",
      "metadata":     {"source": "pipeline"},
      "acl":          "private"
    }

Reference via source_url (recommended for anything beyond small test content):

    {
      "bucket":       "my-bucket",
      "key":          "uploads/report.pdf",
      "source_url":   "https://presigned-url-or-any-https-source/report.pdf",
      "content_type": "application/pdf"
    }

| Field        | Required             | Description                                                          |
|--------------|-----------------------|----------------------------------------------------------------------|
| bucket       | Yes                   | Target S3 bucket                                                     |
| key          | Yes                   | Full S3 key (path + filename)                                        |
| content      | Yes, unless source_url| Object content as string                                             |
| source_url   | Yes, unless content   | HTTPS URL (e.g. pre-signed) to stream the object body from           |
| encoding     | No                    | utf-8 (default) or base64 — how to interpret content. Ignored if source_url is set |
| content_type | No                    | MIME type (default: application/octet-stream)                        |
| metadata     | No                    | Dict of user-defined metadata key-value pairs                        |
| acl          | No                    | S3 canned ACL (e.g. private, public-read). Omit for bucket default.  |

---

## Output (on success)

    {
      "bucket":        "my-bucket",
      "key":           "data/hello.txt",
      "etag":          "32e8455b31d487f301b2be2ed4a1697f",
      "bytes_written": 13,
      "content_type":  "text/plain"
    }

| Field         | Description                              |
|---------------|------------------------------------------|
| bucket        | Bucket the object was written to         |
| key           | Full S3 key of the created object        |
| etag          | MD5 ETag of the uploaded content         |
| bytes_written | Number of bytes uploaded                 |
| content_type  | Content-Type set on the object           |

---

## Scenarios and Edge Cases

Key already exists:
  put_object overwrites silently. No error is returned. Use AWSS3CopyObjectV2 with
  override=false if you want explicit protection against overwrites.

Binary content:
  Set encoding=base64 and pass the base64-encoded string as content.

Large or pre-existing files:
  Use source_url instead of content — the operator streams the body from that URL directly
  into S3, so the payload catalog item never carries the bytes. Works with pre-signed URLs
  from any source (S3, another storage provider, a generated report link, etc.).

source_url and content both provided:
  source_url takes precedence; content and encoding are ignored.

source_url unreachable or returns an error:
  Caught as URLError and returned as status:failed with the underlying error message.

Large objects (>5 GB):
  put_object (used for both inline content and source_url) supports up to 5 GB. For larger
  objects, use multipart upload instead — not supported by this operator.

---

## What this operator does NOT do

- Does not check if the key already exists before writing
- Does not support multipart upload for objects larger than 5 GB
- Does not set server-side encryption — configure at the bucket level
- Does not buffer source_url downloads to disk — content is held in memory before upload
"""

description = """
Uploads an object directly to S3 using put_object. Content can be inline (UTF-8 string or
base64-encoded bytes in the payload) or referenced via source_url — a pre-signed or HTTPS URL
the operator streams the body from, avoiding large blobs in the payload catalog item. Accepts
optional ContentType, user-defined metadata key-value pairs, and S3 canned ACLs. Overwrites
silently if the key already exists — use AWSS3CopyObjectV2 with override=false if explicit
overwrite protection is needed. Auth: IAM role via STS first, fallback to flat access keys in
connection. Returns bucket, key, etag, bytes_written, and content_type on success.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "S3",
    "category": "Storage",
    "tags": ["s3", "object", "upload", "create", "aws"],
    "airflow_equivalent": "S3CreateObjectOperator"
}

version_details = {
    "version": "0.0.0",
    "core": ["0.*"]
}

verified = False

status = "draft"

publisher_notes = """## Publisher Notes

If an object with the same key already exists, it is silently overwritten — there is no conflict check. For versioned buckets, a new version is created rather than overwriting. content is stored as-is; if encoding is set to base64 the content is decoded first. Prefer source_url (a pre-signed or HTTPS URL) over inline content for anything beyond small test files — the operator streams the body directly into S3 instead of carrying it through the payload catalog item. Objects larger than 5 GB are not supported (put_object ceiling) — use multipart upload separately for those.
"""

