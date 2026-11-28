# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Source License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
connection_type = "AWS"

connection = {
  "region": "us-east-1",
  "aws_access_key_id": "",
  "aws_secret_access_key": "",
  "aws_session_token": "",
  "qdrant_host": "qdrant",
  "qdrant_port": 6333,
  "qdrant_api_key": "",
  "qdrant_use_https": False,
  "embedding_model": "sentence-transformers/all-MiniLM-L6-v2"
}

prompt = "Connect to an S3 bucket and the internal demo Qdrant vector database (qdrant) bundled with LeastAction. Used by the AWSS3ToLeastActionQdrant operator to embed and sync S3 objects into Qdrant. Fill in aws_access_key_id/aws_secret_access_key, or leave blank to use an IAM role."

install_docs = """# AWSS3ToQdrantDemo — Connection Setup

Combines S3 read credentials with a pointer to the `qdrant` container bundled with the
LeastAction docker-compose stack (service `qdrant`, port 6333). No additional setup is required
for the Qdrant side when running the bundled demo stack.

## Fields
| Field | Value | Notes |
|---|---|---|
| region | us-east-1 | AWS region of the source bucket |
| aws_access_key_id | "" | Leave empty to use IAM role |
| aws_secret_access_key | "" | Leave empty to use IAM role |
| aws_session_token | "" | Optional, for temporary/assumed-role credentials |
| qdrant_host | qdrant | Internal docker hostname |
| qdrant_port | 6333 | |
| qdrant_api_key | "" | Required only for secured/managed Qdrant deployments |
| qdrant_use_https | false | Set true for managed Qdrant Cloud endpoints |
| embedding_model | sentence-transformers/all-MiniLM-L6-v2 | fastembed/sentence-transformers model id used for both uploads and VectorSync into this connection |

To point this connection at your own Qdrant instance, replace qdrant_host/qdrant_port/qdrant_api_key
with your deployment's details. Change embedding_model to swap the embedding model for everything
that embeds against this connection (in-app uploads, and any VectorSync task pointed at it) - keep
it consistent with whatever model filled an existing collection, since vectors from different
models aren't comparable.
"""

guide_docs = """# AWSS3ToQdrantDemo — Connection Guide

Used by `AWSS3ToLeastActionQdrant` tasks, providing both S3 read credentials and the Qdrant
endpoint in a single connection since the operator talks to both services in one run.
"""

description = "Combined AWS S3 + Qdrant connection for the AWSS3ToLeastActionQdrant sync operator — points at the bundled demo Qdrant instance by default."

publisher = "LeastAction"

metadata = {
    "service": "Qdrant",
    "category": "Demo",
    "tags": ["aws", "s3", "qdrant", "vector-database", "connection", "demo"]
}

version_details = {
    "version": "0.0.0",
    "core": ["0.*"]
}
