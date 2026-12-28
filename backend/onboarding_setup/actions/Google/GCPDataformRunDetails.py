# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
import json
from urllib.parse import quote

import requests
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

ENDPOINT = "https://dataform.googleapis.com"
SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]
STATES = {
    "PENDING": "pending", "QUEUED": "pending", "RUNNING": "running", "CANCELING": "running",
    "SUCCEEDED": "succeeded", "FAILED": "failed", "CANCELLED": "cancelled",
    "SKIPPED": "skipped", "DISABLED": "skipped",
}
# Leaves out the SQL of every job, which can be large.
FIELDS = "nextPageToken,workflowInvocationActions(target,state,failureReason,invocationTiming)"


def run(least_action_action_object, run_id, limit=1000, page_token=None, **kwargs):
    connection = least_action_action_object.get("connection") or {}
    get = reader(connection)
    name = (
        "projects/{project_id}/locations/{location}/repositories/{repository}".format(**connection)
        + "/workflowInvocations/" + quote(str(run_id), safe="")
    )
    # The state is read first: jobs that end in between are read again with the next copy.
    state = STATES.get(get(name, fields="state").get("state"), "running")
    params = {"pageSize": int(limit), "fields": FIELDS}
    if page_token:
        params["pageToken"] = page_token
    page = get(name + ":query", **params)
    return {
        "state": state,
        "items": [read_job(action) for action in page.get("workflowInvocationActions", [])],
        "next_page_token": page.get("nextPageToken") or None,
    }


def reader(connection):
    missing = [key for key in ("project_id", "location", "repository") if not connection.get(key)]
    if missing:
        raise ValueError("The Dataform connection needs " + ", ".join(missing))
    endpoint = (connection.get("api_endpoint") or ENDPOINT).rstrip("/")
    key = connection.get("service_account_json")
    if key:
        key = json.loads(key) if isinstance(key, str) else key
        session = AuthorizedSession(
            service_account.Credentials.from_service_account_info(key, scopes=SCOPES)
        )
    elif endpoint != ENDPOINT:
        session = requests.Session()  # a test server
    else:
        raise ValueError("The Dataform connection has no service_account_json")

    def get(path, **params):
        response = session.get(endpoint + "/v1/" + path, params=params, timeout=15)
        if response.status_code == 403:
            raise ValueError("The service account may not read this Dataform repository")
        if response.status_code == 404:
            raise ValueError("Dataform has nothing at " + path)
        if response.status_code != 200:
            raise ValueError(f"Dataform answered {response.status_code}: {response.text[:200]}")
        return response.json()

    return get


def read_job(action):
    target = action.get("target") or {}
    timing = action.get("invocationTiming") or {}
    return {
        "name": ".".join(part for part in (target.get("schema"), target.get("name")) if part),
        "state": STATES.get(action.get("state"), "pending"),
        "start": timing.get("startTime"),
        "end": timing.get("endTime"),
        "error": action.get("failureReason"),
    }
"""
}

action_variables = {"run_id": "", "limit": 1000}

connection = {
    "service_account_json": "",
    "project_id": "my-gcp-project",
    "location": "us-central1",
    "repository": "my-repository",
}

# Runs in the API through POST /api/v1/action/sync and returns its result to the page.
sync = True
# The API checks every result against this format.
output_format = "run_details"

prompt = (
    "Read one page of the jobs of a Google Dataform workflow run and return them in the "
    "run_details format for the project staging page. It only reads."
)

install_docs = """# GCPDataformRunDetails — Install Guide

No extra packages. Use a Dataform connection whose service account has the role Dataform Viewer.
"""

guide_docs = """# GCPDataformRunDetails — Action Guide

Returns one page of the jobs of one Dataform run: tables, views, assertions and operations, named
dataset.name. A disabled job is reported as skipped.

Nothing needs to be set up. A stage whose run status action is GCPDataformRunStatus finds this
action by its name, with the same connection.

LeastAction asks for every page once, keeps a copy and does the counting, filtering and paging. A
finished run is not read again. A running one is read at most once a minute.
"""

description = "Lists the jobs of one Dataform run in the run_details format."

publisher = "LeastAction"

metadata = {
    "service": "Dataform",
    "category": "Staging",
    "tags": ["staging", "dataform", "run-details"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
