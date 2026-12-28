# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Fills a project's Git tab with sample data, to test it without Google Cloud.

    python3 backend/tests/demo/git_staging_demo.py             # set up and serve until Ctrl+C
    python3 backend/tests/demo/git_staging_demo.py --new-run   # in another terminal: one more run

    python3 backend/tests/demo/git_staging_demo.py --jobs 5000 --validations 2000   # a large project

It needs Git, Python 3.9 or later and a running stack. What is mocked, and what is not, is in
backend/src/core/staging/README.md.
"""

import argparse
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP = os.getenv("DEMO_APP_URL", "http://localhost:8080")
USERNAME = os.getenv("DEMO_USERNAME", "admin123")
PASSWORD = os.getenv("DEMO_PASSWORD", "admin123")
PROJECT = os.getenv("DEMO_PROJECT", "git_staging_demo")
GIT_PORT = int(os.getenv("DEMO_GIT_PORT", "9418"))
API_PORT = int(os.getenv("DEMO_API_PORT", "8899"))
# Docker Desktop reaches this computer's own address. On Linux, set it to the Docker bridge's.
LISTEN = os.getenv("DEMO_LISTEN", "127.0.0.1")
HOST = "host.docker.internal"

FOLDER = Path(tempfile.gettempdir()) / f"leastaction_{PROJECT}"
REPO = FOLDER / "git" / "shop"
RUNS = FOLDER / "runs.json"

OPERATOR = """def initialize(task):
    return {}


def run(task, conn):
    # Queries nothing: it always reports the same passed check.
    checks = [{"name": "Rows (sample)", "status": "passed", "value": "3", "expected": "> 0"}]
    result = {"message": str(task.get("payload")), "checks": checks}
    return {"execution_type": "sync", "status": "success", "result": result}


def check_completion(task, conn, run_details):
    return {"status": run_details.get("status")}


def finish(task, conn, completion, run_details):
    return None
"""


# --- Sample repository -----------------------------------------------------------------------


def git(*args, **env):
    command = ["git", "-C", str(REPO), *args]
    return subprocess.run(
        command, check=True, capture_output=True, text=True, env={**os.environ, **env}
    ).stdout.strip()


def create_repo(validations=0):
    """Three commits on beta. Prod has the first two."""
    if (REPO / ".git").exists():
        return
    REPO.mkdir(parents=True)
    git("init", "-q")
    git("checkout", "-q", "-b", "beta")

    def commit(message, hours_ago, files):
        for name, content in files.items():
            path = REPO / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(content)
        git("add", "-A")
        date = (now() - timedelta(hours=hours_ago)).isoformat()
        identity = ["-c", "user.name=Demo", "-c", "user.email=demo@example.com"]
        git(
            *identity, "-c", "commit.gpgsign=false", "commit", "-q", "-m", message,
            GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date,
        )  # fmt: skip

    def validation(table):
        header = {
            "operator_name": "GitStagingDemoValidator",
            "connection_name": "warehouse",
            "actions": {
                "pre_actions": [
                    {
                        "action_name": "LeastActionCheckRunStep",
                        "action_variables": {"step": f"analytics.{table}"},
                    }
                ]
            },
        }
        return (
            f"/*\n{json.dumps(header, indent=2)}\n*/\nstage={{{{ staging }}}} date={{{{ ds }}}}\n"
        )

    commit("Add orders model", 48, {"models/orders.sqlx": "SELECT 1 AS id\n"})
    names = ["orders", "customers", *(f"t{i:05}" for i in range(validations))]
    commit(
        "Add order and customer validations",
        3,
        {f"validations/{name}_check.sql": validation(name) for name in names},
    )
    git("branch", "prod")
    commit("Change orders model", 2, {"models/orders.sqlx": "SELECT 2 AS id\n"})


# --- Sample runs, served like the Dataform API -------------------------------------------------


def now():
    return datetime.now(timezone.utc)  # noqa: UP017 - also runs on Python 3.9


def sample_run(commit, start, failed=()):
    end = start + timedelta(seconds=20)
    return {
        "id": str(int(start.timestamp())),
        "commit": commit,
        "state": "FAILED" if failed else "SUCCEEDED",
        "start": start.isoformat(),
        "end": end.isoformat(),
        "tables": {
            name: "FAILED" if name in failed else "SUCCEEDED" for name in ("orders", "customers")
        },
    }


def write_runs(new_run=False, jobs=0):
    """Newest first. The customers table fails in prod until --new-run adds a good run."""
    if RUNS.exists():
        runs = json.loads(RUNS.read_text())
        if not new_run:
            return
        for stage in runs:
            runs[stage].insert(0, sample_run(git("rev-parse", stage), now() - timedelta(minutes=1)))
    else:
        first = git("rev-list", "--max-parents=0", "beta")
        yesterday, recent = now() - timedelta(days=1), now() - timedelta(minutes=1)
        runs = {
            "beta": [sample_run(git("rev-parse", "beta"), recent), sample_run(first, yesterday)],
            "prod": [
                sample_run(git("rev-parse", "prod"), recent, failed=["customers"]),
                sample_run(first, yesterday),
            ],
        }
        for stage in runs:
            for run in runs[stage]:
                run["more_tables"] = jobs
    RUNS.write_text(json.dumps(runs, indent=2))


def all_tables(run):
    """The named tables, and in a large project thousands more. A few of those fail."""
    more = {
        f"t{i:05}": "FAILED" if i % 500 == 7 else "SUCCEEDED"
        for i in range(run.get("more_tables", 0))
    }
    return {**run["tables"], **more}


def dataform_answer(path, params):
    match = re.match(
        r"/v1/(projects/shop-(beta|prod)/locations/[^/]+/repositories/shop)/(.*)", path
    )
    if not match:
        return None
    base, stage, rest = match.groups()
    runs = {run["id"]: run for run in json.loads(RUNS.read_text())[stage]}
    config = {
        "name": f"{base}/workflowConfigs/daily",
        "releaseConfig": f"{base}/releaseConfigs/main",
        "cronSchedule": "0 6 * * *",
        "timeZone": "Europe/Berlin",
    }
    kind, _, name = rest.partition("/")
    if kind == "workflowConfigs":
        return config if name else {"workflowConfigs": [config]}
    if kind == "releaseConfigs":
        return {"releaseCompilationResult": f"{base}/compilationResults/released"}
    if kind == "compilationResults":
        commit = git("rev-parse", stage) if name == "released" else runs[name]["commit"]
        return {"resolvedGitCommitSha": commit}
    if kind != "workflowInvocations":
        return None
    if name.endswith(":query"):
        run = runs[name[: -len(":query")]]
        timing = {"startTime": run["start"], "endTime": run["end"]}
        tables = list(all_tables(run).items())
        start = int(params.get("pageToken", 0))
        end = start + min(int(params.get("pageSize", 50)), 1000)
        return {
            "workflowInvocationActions": [
                {
                    "target": {"schema": "analytics", "name": table},
                    "state": state,
                    "invocationTiming": timing,
                    **({"failureReason": "Sample failure"} if state == "FAILED" else {}),
                }
                for table, state in tables[start:end]
            ],
            **({"nextPageToken": str(end)} if end < len(tables) else {}),
        }
    if name:
        return {"state": runs[name]["state"]}
    return {
        "workflowInvocations": [
            {
                "name": f"{base}/workflowInvocations/{run['id']}",
                "workflowConfig": config["name"],
                "resolvedCompilationResult": f"{base}/compilationResults/{run['id']}",
                "state": run["state"],
                "invocationTiming": {"startTime": run["start"], "endTime": run["end"]},
            }
            for run in runs.values()
        ]
    }


class DataformHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        url = urllib.parse.urlparse(self.path)
        answer = dataform_answer(url.path, dict(urllib.parse.parse_qsl(url.query)))
        body = json.dumps(answer or {}).encode()
        self.send_response(200 if answer else 404)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


# --- LeastAction ---------------------------------------------------------------------------------


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class App:
    def __init__(self):
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()), NoRedirect()
        )

    def send(self, url, data=None, json_body=None):
        request = urllib.request.Request(url)
        if json_body is not None:
            request.data = json.dumps(json_body).encode()
            request.add_header("Content-Type", "application/json")
        elif data is not None:
            request.data = urllib.parse.urlencode(data).encode()
        try:
            return self.opener.open(request, timeout=60)
        except urllib.error.HTTPError as e:
            # 409: the scheduler already runs, or is already stopped.
            if e.code in (302, 303, 307, 409):
                return e
            raise SystemExit(f"{url.split('?')[0]}: {e.code} {e.read().decode()[:500]}") from e
        except urllib.error.URLError as e:
            raise SystemExit(f"LeastAction does not answer at {APP}: {e.reason}") from e

    def login(self):
        callback = f"{APP}/public/callback"
        query = {"client_id": "frontend", "redirect_uri": callback, "state": "demo"}
        self.send(f"{APP}/api/v1/auth?{urllib.parse.urlencode(query)}")
        name = urllib.parse.urlencode({"username": USERNAME})
        form = {"username": USERNAME, "password": PASSWORD}
        location = self.send(f"{APP}/api/v1/login?{name}", data=form).headers["location"]
        for _ in range(5):
            if location.startswith(callback):
                break
            location = self.send(location).headers["location"]
        code = urllib.parse.parse_qs(urllib.parse.urlparse(location).query)["code"][0]
        credentials = {"code": code, "provider": "leastaction"}
        self.post("/token", grant_type="authorization_code", credentials=credentials)

    def post(self, path, **body):
        return json.loads(self.send(f"{APP}/api/v1{path}", json_body=body).read())

    def find(self, item_type, name=None, **filters):
        filters = {"item_type": item_type, **({"name": name} if name else {}), **filters}
        found = self.post(
            "/catalog/search",
            item_filter=filters,
            pagination={"page": 1, "per_page": 200},
            projection={"include": ["name"]},
        )["items"]
        # The API's name filter also finds longer names.
        found = [item for item in found if name in (None, item["name"])]
        return str(found[0].get("laui") or found[0]["_id"]) if found else None

    def ensure(self, item_type, name, parent, **fields):
        laui = self.find(item_type, name, parent_laui=parent)
        if laui:
            return laui
        body = {"item_type": item_type, "name": name, "parent_laui": parent, **fields}
        laui = self.post("/catalog/create", **body)["item_laui"]
        if item_type.startswith("folder."):
            time.sleep(3)  # access to a new folder is granted in the background
        return laui


def set_up(app, scheduler=True):
    account = app.find("folder.account")
    project = app.ensure("folder.project", PROJECT, account, account_laui=account)
    ids = {"project_laui": project, "account_laui": account}
    connections = app.ensure("folder.connection", "connection", project, **ids)
    operators = app.ensure("folder.operator", "operator", project, **ids)

    def connection(name, content):
        name = f"{PROJECT}_{name}"
        app.ensure(
            "connection", name, connections, connection_type="generic", content=content, **ids
        )
        return name

    git_connection = connection("git", {"git_username": "", "git_token": ""})
    warehouse = connection("warehouse", {"note": "Not used by the sample operator"})
    app.ensure(
        "operator",
        "GitStagingDemoValidator",
        operators,
        operator_type="generic",
        codeblock={"main.py": OPERATOR},
        bashblock={"script.sh": ""},
        payload="sample",
        **ids,
    )
    start = app.find("action", "LeastActionGitStagingStart")
    if not start:
        raise SystemExit("Run setup first: docker compose run --rm setup-helper")
    for stage in ("beta", "prod"):
        dataform = connection(
            f"dataform_{stage}",
            {
                "project_id": f"shop-{stage}",
                "location": "us-central1",
                "repository": "shop",
                "api_endpoint": f"http://{HOST}:{API_PORT}",
            },
        )
        settings = {
            "git": {
                "repo_url": f"git://{HOST}:{GIT_PORT}/shop",
                "branch": stage,
                "folder_path": "validations",
                "connection": git_connection,
                "connections": {"warehouse": warehouse},
            },
            "run_status": {"action": "GCPDataformRunStatus", "connection": dataform},
        }
        variables = {"project_laui": project, "stage": stage, "settings": settings}
        result = app.post("/action/sync", item_laui=start, action_variables=variables)["result"]
        if result.get("error"):
            raise SystemExit(f"{stage}: {result['error']}")
        print(f"Started {stage}", *result["warnings"])
    if scheduler:
        app.post("/cron/manage", project_laui=project, action="START")
    return project


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--new-run", action="store_true", help="add a successful run and exit")
    parser.add_argument("--jobs", type=int, default=0, help="more tables per run, at first start")
    parser.add_argument(
        "--validations", type=int, default=0, help="more validations, at first start"
    )
    parser.add_argument(
        "--no-scheduler", action="store_true", help="do not run validations, only show the page"
    )
    args = parser.parse_args()
    if args.new_run:
        if not RUNS.exists():
            raise SystemExit("Start the demo first")
        write_runs(new_run=True)
        print("Added a run to beta and prod. Validations use it within about two minutes,")
        print("or select Rerun on the Git tab.")
        return

    create_repo(args.validations)
    write_runs(jobs=args.jobs)
    server = ThreadingHTTPServer((LISTEN, API_PORT), DataformHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    daemon = subprocess.Popen(
        ["git", "daemon", f"--listen={LISTEN}", f"--port={GIT_PORT}", "--reuseaddr",
         "--export-all", f"--base-path={FOLDER / 'git'}", str(FOLDER / "git")]
    )  # fmt: skip
    app, project = App(), None
    try:
        app.login()
        project = set_up(app, scheduler=not args.no_scheduler)
        query = {"itemtype": "folder.project", "itemname": PROJECT, "laui": project}
        print(f"\nOpen the Git tab of {APP}/path?{urllib.parse.urlencode(query)}")
        print(f"Sample repository: {REPO}\nSample runs:       {RUNS}\nCtrl+C stops the demo.")
        daemon.wait()
    except KeyboardInterrupt:
        print("\nStopping")
    finally:
        daemon.terminate()
        server.shutdown()
        if project:
            app.post("/cron/manage", project_laui=project, action="STOP")
            print(f"The scheduler of {PROJECT} is stopped. Delete the project to remove the demo.")


if __name__ == "__main__":
    main()
