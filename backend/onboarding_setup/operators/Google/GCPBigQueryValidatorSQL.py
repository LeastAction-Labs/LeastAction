# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
operator_type = "bigquery"

bashblock = {"script.sh": "pip install google-cloud-bigquery"}

codeblock = {
    "main.py": '''
import ast
import json
import operator
from datetime import UTC, datetime
from html import escape

import yaml
from google.cloud import bigquery
from google.oauth2 import service_account

from src.common.logger.logger import log_error, log_info
from src.core.dataplane.executors import _BQ_SYNONYMS, _pick
from src.core.staging.catalog import CatalogClient

COMPARE = {
    ast.Gt: operator.gt, ast.Lt: operator.lt, ast.GtE: operator.ge,
    ast.LtE: operator.le, ast.Eq: operator.eq, ast.NotEq: operator.ne,
}
MAX_ROWS = 1000


def initialize(task):
    """Reads the field names that inspect_data reads, so one connection works for both."""
    settings = task.get("connection") or {}
    options = {
        "project": _pick(settings, "project", _BQ_SYNONYMS) or None,
        "location": _pick(settings, "location", _BQ_SYNONYMS) or None,
    }
    info = _pick(settings, "credentials", _BQ_SYNONYMS) or settings.get("service_account_json")
    if info:
        info = json.loads(info) if isinstance(info, str) else info
        options["credentials"] = service_account.Credentials.from_service_account_info(info)
        options["project"] = options["project"] or info.get("project_id")
    # Without a key, Google's default login of the machine is used.
    return bigquery.Client(**options)


def run(task, conn):
    try:
        config = task.get("payload") or {}
        if isinstance(config, str):
            config = yaml.safe_load(config) or {}
        queries = config.get("queries") or []
        if not queries:
            raise ValueError("The payload has no queries")
        limit = (task.get("connection") or {}).get("maximum_bytes_billed")
        checks = [run_check(conn, query, index, limit) for index, query in enumerate(queries, 1)]
    except Exception as e:
        return {"execution_type": "sync", "status": "failed", "error": str(e)}

    failed = [check for check in checks if check["status"] == "failed"]
    passed = sum(check["status"] == "passed" for check in checks)
    message = f"{passed} of {len(checks)} checks passed"
    title = config.get("report_title") or task.get("name") or "Validation"
    result = {"message": message, "checks": checks}
    if config.get("table"):
        result["table"] = str(config["table"])
    if config.get("output_parent_laui"):
        result["report_laui"] = save_report(task, title, message, checks, config["output_parent_laui"])
    output = {
        "execution_type": "sync",
        "status": "failed" if failed else "success",
        "result": result,
    }
    if failed:
        names = ", ".join(check["name"] for check in failed)
        output["error"] = f"{len(failed)} of {len(checks)} checks failed: {names}"
    return output


def run_check(client, query, index, limit):
    """A failed "critical" check fails the task; "warning" and "info" are only reported."""
    severity = str(query.get("severity", "critical")).lower()
    condition = str(query.get("pass_condition", "row_count > 0"))
    check = {
        "name": str(query.get("name") or f"Check {index}"),
        "description": query.get("description"),
        "expected": str(query.get("expected") or condition),
    }
    try:
        options = bigquery.QueryJobConfig(maximum_bytes_billed=int(limit) if limit else None)
        rows = client.query(query["sql"], job_config=options).result()
        values = {"row_count": rows.total_rows}
        found = [dict(row) for _, row in zip(range(MAX_ROWS), rows)]
        if len(found) == 1:
            values.update(found[0])
        ok = bool(evaluate(ast.parse(condition, mode="eval").body, values))
        check["value"] = ", ".join(f"{key} = {value}" for key, value in list(values.items())[-3:])
    except Exception as e:
        # A check that cannot run never counts as passed.
        check["value"] = f"Could not run: {e}"
        ok = False
    check["status"] = "passed" if ok else "failed" if severity == "critical" else "warning"
    return check


def evaluate(node, values):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in ("true", "false"):
            return node.id == "true"
        if node.id not in values:
            raise ValueError(f"pass_condition uses '{node.id}', which the query does not return")
        return values[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -evaluate(node.operand, values)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not evaluate(node.operand, values)
    if isinstance(node, ast.BoolOp):
        results = (evaluate(value, values) for value in node.values)
        return all(results) if isinstance(node.op, ast.And) else any(results)
    if isinstance(node, ast.Compare) and all(type(op) in COMPARE for op in node.ops):
        left = evaluate(node.left, values)
        for op, right_node in zip(node.ops, node.comparators):
            right = evaluate(right_node, values)
            if left is None or right is None or not COMPARE[type(op)](left, right):
                return False
            left = right
        return True
    raise ValueError("pass_condition may only compare columns and numbers")


def save_report(task, title, message, checks, folder):
    now = datetime.now(UTC)
    try:
        report = CatalogClient(task.get("user_access_token")).save({
            "item_type": "html_report",
            "name": f"{title} {now.strftime('%Y-%m-%d %H-%M-%S')}",
            "description": message,
            "html": render(title, message, checks, now),
            "parent_laui": str(folder),
            "project_laui": str(task.get("project_laui")),
            "account_laui": str(task.get("account_laui")),
        })
        log_info("task", "save_report", "saved", f"Report saved as {report}")
        return report
    except Exception as e:
        # The checks decide the result; a report that cannot be saved does not.
        log_error("task", "save_report", "failed", f"Could not save the report: {e}")
        return None


def render(title, message, checks, now):
    colors = {"passed": "#15803d", "warning": "#b45309", "failed": "#b91c1c"}
    rows = "".join(
        "<tr><td>{name}<br><small>{description}</small></td>"
        "<td style='color:{color}'><b>{status}</b></td><td>{value}</td><td>{expected}</td></tr>".format(
            name=escape(check["name"]), description=escape(str(check.get("description") or "")),
            color=colors[check["status"]], status=check["status"].capitalize(),
            value=escape(str(check.get("value") or "")), expected=escape(check["expected"]),
        )
        for check in checks
    )
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>" + escape(title) + "</title><style>"
        "body{font-family:sans-serif;margin:32px;color:#111;background:#fff}"
        "table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ddd;padding:8px;"
        "text-align:left;vertical-align:top}small{color:#555}</style></head><body><h1>"
        + escape(title) + "</h1><p>" + escape(message) + ". " + now.strftime("%Y-%m-%d %H:%M UTC")
        + "</p><table><tr><th>Check</th><th>Result</th><th>Value</th><th>Expected</th></tr>"
        + rows + "</table></body></html>"
    )


def check_completion(task, conn, run_details):
    return {"status": (run_details or {}).get("status", "failed")}


def finish(task, conn, completion, run_details):
    if conn:
        conn.close()
'''
}

connection = {
    "credentials_json": "",
    "project_id": "my-gcp-project",
    "location": "US",
    "maximum_bytes_billed": 10000000000,
}

payload = """
report_title: 'Orders'
output_parent_laui: '{{ report_folder }}'

queries:
  - name: 'Orders are loaded'
    description: 'The table has rows for the run date'
    sql: "SELECT COUNT(*) AS orders FROM `{{ gcp_project }}.analytics.orders` WHERE order_date = DATE('{{ ds }}')"
    severity: critical
    pass_condition: 'orders > 0'

  - name: 'No missing customer'
    sql: "SELECT COUNTIF(customer_id IS NULL) AS missing FROM `{{ gcp_project }}.analytics.orders`"
    severity: warning
    pass_condition: 'missing == 0'
"""

prompt = (
    "Run SQL data quality checks against BigQuery from a YAML payload. Each query has name, sql, "
    "severity (critical, warning or info) and pass_condition, a comparison that uses the columns of "
    "a one-row result or row_count. A failed critical check fails the task. Set output_parent_laui "
    "to a report folder to save an HTML report."
)

install_docs = """# GCPBigQueryValidatorSQL — Install Guide

    pip install google-cloud-bigquery

Create a service account with BigQuery Job User on the project and BigQuery Data Viewer on the
datasets to check. Create a connection of the type connection.gcp and paste the JSON key into
credentials_json. The agent tools inspect_data and gcp_bigquery can use the same connection.
Without a key, the default Google login of the machine is used.

maximum_bytes_billed is optional. BigQuery refuses a check that would read more.
"""

guide_docs = """# GCPBigQueryValidatorSQL — Operator Guide

Runs SQL checks against BigQuery, saves an HTML report and returns the output format that the
project staging page shows.

## Payload (YAML)

    report_title: 'Orders'
    output_parent_laui: '{{ report_folder }}'
    queries:
      - name: 'Orders are loaded'
        sql: "SELECT COUNT(*) AS orders FROM `{{ gcp_project }}.analytics.orders`"
        severity: critical
        pass_condition: 'orders > 0'

- severity: a failed `critical` check fails the task. `warning` and `info` checks are reported.
- pass_condition: compares the columns of a one-row result, or `row_count`. A check whose query
  fails, or whose value is NULL, does not pass.
- expected: optional text to show instead of pass_condition.

## Output

    {
      "execution_type": "sync",
      "status": "failed",
      "error": "1 of 2 checks failed: Orders are loaded",
      "result": {
        "message": "1 of 2 checks passed",
        "checks": [{"name": "Orders are loaded", "status": "failed",
                    "value": "orders = 0", "expected": "orders > 0"}],
        "report_laui": "..."
      }
    }
"""

description = "Runs SQL data quality checks against BigQuery and saves an HTML report."

publisher = "LeastAction"

metadata = {
    "service": "BigQuery",
    "category": "Data Quality",
    "tags": ["bigquery", "validation", "data-quality", "sql", "checks", "report"],
    "airflow_equivalent": "BigQueryCheckOperator",
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
