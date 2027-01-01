# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
connection_type = "dataform"

connection = {
    "service_account_json": "",
    "project_id": "my-gcp-project",
    "location": "us-central1",
    "repository": "my-repository",
}

prompt = "Configure read-only access to one Dataform repository for the project staging page."

install_docs = """# Dataform — Connection Setup

1. In the Google Cloud project that runs Dataform, create a service account.
2. Give it the role Dataform Viewer (roles/dataform.viewer). It needs no other role.
3. Create a JSON key and paste its content into service_account_json.
4. Fill in project_id, location and repository.

Create one connection for beta and one for prod.
"""

guide_docs = """# Dataform — Connection Guide

Used by the actions GCPDataformRunStatus and GCPDataformRunDetails, which only read.
"""

description = "Read-only access to a Dataform repository."

publisher = "LeastAction"

metadata = {
    "service": "Dataform",
    "category": "Data Engineering",
    "tags": ["dataform", "bigquery", "google", "connection"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
