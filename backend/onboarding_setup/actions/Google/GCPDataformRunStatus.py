# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
import json
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import requests
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

ENDPOINT = "https://dataform.googleapis.com"
SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]
STATES = {
    "PENDING": "pending", "RUNNING": "running", "CANCELING": "running", "SUCCEEDED": "succeeded",
    "FAILED": "failed", "CANCELLED": "cancelled", "SKIPPED": "skipped", "DISABLED": "skipped",
}


def run(least_action_action_object, workflow_config="", limit=10, **kwargs):
    connection = least_action_action_object.get("connection") or {}
    missing = [key for key in ("project_id", "location", "repository") if not connection.get(key)]
    if missing:
        raise ValueError("The Dataform connection needs " + ", ".join(missing))
    get = reader(connection)
    parent = "projects/{project_id}/locations/{location}/repositories/{repository}".format(**connection)
    config = find_config(get, parent, workflow_config)
    result = {"step_label": "tables", "runs": []}
    if config.get("cronSchedule") and not config.get("disabled"):
        result["schedule"] = {
            "cron": config["cronSchedule"],
            "time_zone": config.get("timeZone") or "UTC",
        }
    if config.get("releaseConfig"):
        release = get(config["releaseConfig"])
        if release.get("releaseCompilationResult"):
            compiled = get(release["releaseCompilationResult"])
            result["released_commit"] = compiled.get("resolvedGitCommitSha")

    # Dataform only sorts by name. Names start with the time, so this is newest first.
    listed = get(parent + "/workflowInvocations", pageSize=int(limit), orderBy="name desc")
    with ThreadPoolExecutor(max_workers=6) as pool:
        result["runs"] = list(pool.map(
            lambda item: read_run(get, item, config["name"], connection),
            listed.get("workflowInvocations", []),
        ))
    return result


def reader(connection):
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


def find_config(get, parent, name):
    if name:
        return get(parent + "/workflowConfigs/" + quote(name))
    configs = get(parent + "/workflowConfigs", pageSize=100).get("workflowConfigs", [])
    configs = [config for config in configs if config.get("cronSchedule")]
    if len(configs) != 1:
        raise ValueError(
            f"The repository has {len(configs)} scheduled workflow configurations; "
            "name the one to follow in the workflow_config variable"
        )
    return configs[0]


def read_run(get, item, config_name, connection):
    timing = item.get("invocationTiming") or {}
    compiled = item.get("resolvedCompilationResult") or item.get("compilationResult")
    run_id = item["name"].rsplit("/", 1)[-1]
    steps, token = [], None
    while True:
        page = get(item["name"] + ":query", pageSize=1000, **({"pageToken": token} if token else {}))
        steps += [read_step(action) for action in page.get("workflowInvocationActions", [])]
        token = page.get("nextPageToken")
        if not token:
            break
    return {
        "id": run_id,
        "commit": get(compiled).get("resolvedGitCommitSha") if compiled else None,
        "state": STATES.get(item.get("state"), "running"),
        "scheduled": item.get("workflowConfig") == config_name,
        "start": timing.get("startTime"),
        "end": timing.get("endTime"),
        "url": (
            "https://console.cloud.google.com/bigquery/dataform/locations/"
            f"{quote(connection['location'])}/repositories/{quote(connection['repository'])}"
            f"/workflows/{quote(run_id)}?project={quote(connection['project_id'])}"
        ),
        "steps": steps,
    }


def read_step(action):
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

action_variables = {"workflow_config": "", "limit": 10}

connection = {
    "service_account_json": "",
    "project_id": "my-gcp-project",
    "location": "us-central1",
    "repository": "my-repository",
}

# Runs in the API through POST /api/v1/action/sync and returns its result to the page.
sync = True
# The API checks every result against this format.
output_format = "run_status"

prompt = (
    "Read the schedule and latest workflow runs of a Google Dataform repository and return them "
    "in the run_status format for the project staging page. It only reads."
)

install_docs = """# GCPDataformRunStatus — Install Guide

No extra packages. Use a Dataform connection whose service account has the role Dataform Viewer.
"""

guide_docs = """# GCPDataformRunStatus — Action Guide

Reports a stage's Dataform runs to the project's Git tab. Name it in the stage's settings:

    "run_status": {
      "action": "GCPDataformRunStatus",
      "connection": "dataform_beta",
      "variables": {"workflow_config": "daily"}
    }

- workflow_config: the scheduled workflow configuration to follow. Leave it empty if the
  repository has only one.
- limit: how many of the latest runs to read.

Steps are tables, named dataset.table. A disabled table is reported as skipped.
"""

description = "Reports the latest Dataform runs in the run_status format."

publisher = "LeastAction"

metadata = {
    "service": "Dataform",
    "category": "Staging",
    "tags": ["staging", "dataform", "run-status"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
