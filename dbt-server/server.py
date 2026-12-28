import subprocess
import json
import os
import re
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

DBT_PROJECT_DIR = os.environ.get("DBT_PROJECT_DIR", "/dbt/demo_project")
PORT = int(os.environ.get("PORT", "8001"))

# dbt cannot run twice against the same project concurrently (shared target/ dir +
# manifest), so serialise the actual builds behind this lock. The HTTP server is
# threaded (ThreadingHTTPServer), so /health and the list endpoints stay responsive
# while a build holds the lock — that is what stops a second dbt task's /health
# probe (10s timeout in DBTRunModel.initialize) from failing while a build runs.
_dbt_lock = threading.RLock()

# A request with "git_branch" runs that branch of this repository instead of the bundled
# project. The address is fixed here: a dbt project can run any SQL, so a request must not
# be able to name another one.
GIT_REPO_URL = os.environ.get("DBT_GIT_REPO_URL", "")
CHECKOUTS = os.environ.get("DBT_CHECKOUTS", "/dbt/checkouts")
KEEP_RUNS = 200


class RequestError(Exception):
    """The request cannot be run as it is."""


def _dbt_cmd(args, project_dir=DBT_PROJECT_DIR, schema=None):
    env = {**os.environ, "DBT_SCHEMA": schema} if schema else None
    target = ["--target", "staging"] if schema else []
    with _dbt_lock:
        return subprocess.run(
            ["dbt"]
            + args
            + target
            + ["--project-dir", project_dir, "--profiles-dir", DBT_PROJECT_DIR],
            capture_output=True,
            text=True,
            timeout=300,
            env=env,
        )


def _git(*args, cwd=None):
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise RequestError(f"git {args[0]} failed: {done.stderr.strip()[-300:]}")
    return done.stdout.strip()


def _checkout(branch, run_id):
    """Check out the branch's latest commit and return (folder, commit).

    Every request with the same run_id gets the commit of the first one, so all models of a
    run come from one commit even if somebody pushes in the middle.
    """
    folder = os.path.join(CHECKOUTS, branch.replace("/", "__"))
    if not os.path.isdir(os.path.join(folder, ".git")):
        os.makedirs(folder, exist_ok=True)
        _git("init", "-q", folder)
        _git("remote", "add", "origin", GIT_REPO_URL, cwd=folder)
    _git("fetch", "-q", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}", cwd=folder)
    commit = _git("rev-parse", f"refs/remotes/origin/{branch}", cwd=folder)
    if run_id:
        runs_file = os.path.join(folder, ".git", "leastaction_runs.json")
        try:
            with open(runs_file) as f:
                runs = json.load(f)
        except (OSError, ValueError):
            runs = {}
        commit = runs.setdefault(run_id, commit)
        with open(runs_file, "w") as f:
            json.dump(dict(list(runs.items())[-KEEP_RUNS:]), f)
    _git("checkout", "-q", "--force", "--detach", commit, cwd=folder)
    return folder, commit


def _run_model(body):
    model = body["model"]
    args = ["seed"] if model == "seed" else ["run", "--select", model]
    branch = body.get("git_branch")
    if not branch:
        return _dbt_cmd(args), None
    schema = body.get("schema") or ""
    if not GIT_REPO_URL:
        raise RequestError("DBT_GIT_REPO_URL is not set on the dbt server")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", branch) or ".." in branch:
        raise RequestError("'git_branch' is not a valid branch name")
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", schema):
        raise RequestError("'git_branch' also needs a 'schema' of lowercase letters and digits")
    with _dbt_lock:
        folder, commit = _checkout(branch, str(body.get("run_id") or ""))
        return _dbt_cmd(args, folder, schema), commit


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            self._json_response(200, {"status": "ok"})
        elif self.path == "/list-models":
            self._handle_list_models()
        elif self.path == "/list-models-detail":
            self._handle_list_models_detail()
        else:
            self._json_response(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/run-model":
            self._handle_run_model()
        elif self.path == "/run-seed":
            self._handle_run_seed()
        elif self.path == "/run-select":
            self._handle_run_select()
        else:
            self._json_response(404, {"error": "not found"})

    def _handle_list_models(self):
        models_dir = os.path.join(DBT_PROJECT_DIR, "models")
        models = [f[:-4] for f in os.listdir(models_dir) if f.endswith(".sql")]
        self._json_response(200, {"models": sorted(models)})

    def _handle_list_models_detail(self):
        models_dir = os.path.join(DBT_PROJECT_DIR, "models")
        models = []
        for f in sorted(os.listdir(models_dir)):
            if f.endswith(".sql"):
                path = os.path.join(models_dir, f)
                with open(path) as fh:
                    content = fh.read()
                refs = []
                for m in re.finditer(
                    r"\{\{\s*ref\s*\(\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}", content
                ):
                    refs.append(m.group(1))
                models.append({"name": f[:-4], "refs": refs})
        self._json_response(200, {"models": models})

    def _handle_run_model(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}
            model = body.get("model", "").strip()
            if not model:
                self._json_response(400, {"error": "missing 'model' field"})
                return
            result, commit = _run_model({**body, "model": model})
            self._json_response(
                200,
                {
                    "success": result.returncode == 0,
                    "returncode": result.returncode,
                    "stdout": result.stdout,
                    "stderr": result.stderr,
                    "commit": commit,
                },
            )
        except RequestError as e:
            self._json_response(400, {"error": str(e), "success": False})
        except subprocess.TimeoutExpired:
            self._json_response(504, {"error": "dbt run timed out", "success": False})
        except Exception as e:
            self._json_response(500, {"error": str(e), "success": False})

    def _handle_run_seed(self):
        try:
            result = _dbt_cmd(["seed"])
            self._json_response(
                200,
                {
                    "success": result.returncode == 0,
                    "returncode": result.returncode,
                    "stdout": result.stdout,
                    "stderr": result.stderr,
                },
            )
        except subprocess.TimeoutExpired:
            self._json_response(504, {"error": "dbt seed timed out", "success": False})
        except Exception as e:
            self._json_response(500, {"error": str(e), "success": False})

    def _handle_run_select(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}
            model = body.get("model", "").strip()
            if not model:
                self._json_response(400, {"error": "missing 'model' field"})
                return
            result = _dbt_cmd(["run", "--select", model])
            self._json_response(
                200,
                {
                    "success": result.returncode == 0,
                    "returncode": result.returncode,
                    "stdout": result.stdout,
                    "stderr": result.stderr,
                },
            )
        except subprocess.TimeoutExpired:
            self._json_response(504, {"error": "dbt run timed out", "success": False})
        except Exception as e:
            self._json_response(500, {"error": str(e), "success": False})

    def _json_response(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, format, *args):
        print(f"[dbt-server] {args[0]}")


if __name__ == "__main__":
    print(f"[dbt-server] Starting on port {PORT}, project dir: {DBT_PROJECT_DIR}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
