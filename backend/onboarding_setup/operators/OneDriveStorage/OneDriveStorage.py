# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Microsoft OneDrive as the team's document storage backend (replaces S3).

Unlike Google Drive, where the knowledge connector (../Drive/DriveToLeastActionKnowledge.py)
doubles as storage via its ``purpose`` field, there is no separate "OneDrive" knowledge
connector to fold this into, so it stays a standalone connector — no real sync work, this
connection is just read directly by the storage layer. Auth is Microsoft OAuth (Graph
``Files.ReadWrite`` scope — Graph has no per-app-created-files-only scope equivalent to
Drive's ``drive.file``, so this can see the rest of the account's OneDrive too; the storage
layer only ever addresses files by ids it created).
"""
operator_type = "OneDriveStorage"

codeblock = {"main.py": '''
def initialize(least_action_task_object):
    """No-op: nothing to set up before run() — the connection is read directly
    by the storage layer, not by this task."""
    return {}


def run(least_action_task_object, client):
    """No-op: this connection is read directly by the storage layer on demand
    (uploads, template builds, fills, exports) — there is nothing to sync."""
    return {
        "execution_type": "sync", "status": "success",
        "result": {"message": "OneDrive storage connection is live."},
    }


def check_completion(least_action_task_object, client, run_details):
    return {
        "status": run_details.get("status", "success"),
        "message": "OneDrive storage connection check complete",
        "output": run_details.get("result", {}),
    }


def finish(least_action_task_object, client, completion_details, run_details):
    pass
'''}

connection = {
    "_connector": {
        "display_name": "OneDrive (Document Storage)", "target": "storage", "default_cron": "ADHOC",
    },
    "purpose": {
        "label": "Use for", "type": "select", "required": True,
        "options": ["input", "output", "both"],
        "help": "input: uploaded source files and templates. output: generated/filled documents. "
                "both: use this one OneDrive account for both.",
    },
    "microsoft_auth": {
        "label": "Microsoft account", "type": "oauth", "provider": "microsoft", "required": True,
        "scopes": ["Files.ReadWrite", "offline_access"],
        "help": "Connect the Microsoft account this team's documents will be stored in.",
    },
    "folder_id": {
        "label": "OneDrive folder ID (optional)", "type": "text", "required": False,
        "help": "Leave blank to store files at the root of the connected account's OneDrive.",
    },
}

payload = {}

prompt = (
    "This operator has no real sync work — it exists only so 'Connect a tool' can save a "
    "Microsoft refresh token (Files.ReadWrite scope) as the team's document storage backend. "
    "run() should just return a success status without calling any external API."
)

description = """
Connects a OneDrive account as this team's storage backend for document binaries —
uploaded source files and the documents agents generate — in place of the old shared
S3 bucket. Scoped by "purpose" (input or output) so a team can mix providers. The connection
holds only a refresh token; the storage layer mints access tokens on demand. This operator's
scheduled task is a no-op — storage reads/writes happen directly against the connection, not
via a sync run.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "OneDrive",
    "category": "Connectors",
    "tags": ["onedrive", "microsoft", "storage", "connector", "oauth"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}

verified = False

status = "draft"
