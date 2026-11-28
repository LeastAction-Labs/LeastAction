# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
codeblock = {
    "main.py": '''import csv
import io
import json
import re
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from urllib.parse import quote

from src.common.logger.logger import log_info, log_error

LT, GT, SL = chr(60), chr(62), chr(47)

_ROW_PAT = LT + "tr[^" + GT + "]*" + GT + "(.*?)" + LT + SL + "tr" + GT
_CELL_PAT = LT + "t[hd][^" + GT + "]*" + GT + "(.*?)" + LT + SL + "t[hd]" + GT
_TAG_PAT = LT + "[^" + GT + "]+" + GT
_ROW_RE = re.compile(_ROW_PAT, re.IGNORECASE | re.DOTALL)
_CELL_RE = re.compile(_CELL_PAT, re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(_TAG_PAT)

BASE_URL = "http://backend:8000/api/v1"


def _clean(cell):
    text = _TAG_RE.sub("", cell)
    amp = chr(38)
    text = text.replace(amp + "nbsp;", " ").replace(amp + "amp;", amp)
    text = text.replace(amp + "lt;", LT).replace(amp + "gt;", GT)
    return text.strip()


def _grid(markup):
    rows = []
    for row_match in _ROW_RE.finditer(markup or ""):
        cells = [_clean(c) for c in _CELL_RE.findall(row_match.group(1))]
        if cells:
            rows.append(cells)
    return rows


def _last_n_days(rows, n):
    if not rows or not n or n <= 0:
        return rows
    width = max(len(r) for r in rows)
    if width - 1 <= n:
        return rows
    keep = width - n
    return [[r[0]] + list(r[keep:width]) for r in rows]


def _span_text(rows, stamp):
    if len(rows) > 1 and len(rows[0]) > 1:
        return "Report generated " + stamp + " | " + str(rows[0][1]) + " to " + str(rows[0][-1])
    return "Report generated " + stamp


def _build_body(rows, title, generated):
    parts = []
    parts.append(LT + "div" + GT)
    parts.append(LT + "h2" + GT + str(title) + LT + SL + "h2" + GT)
    parts.append(LT + "p" + GT + str(generated) + LT + SL + "p" + GT)
    parts.append(LT + "table" + GT)

    parts.append(LT + "tr" + GT)
    for c in rows[0]:
        parts.append(LT + "th" + GT + str(c) + LT + SL + "th" + GT)
    parts.append(LT + SL + "tr" + GT)

    for i, row in enumerate(rows[1:]):
        parts.append(LT + "tr" + GT)
        for c in row:
            parts.append(LT + "td" + GT + str(c) + LT + SL + "td" + GT)
        parts.append(LT + SL + "tr" + GT)

    parts.append(LT + SL + "table" + GT)
    parts.append(LT + SL + "div" + GT)
    return "".join(parts)


def _get(url, token, params=None):
    import urllib.request

    headers = {"Cookie": "frontend_token=" + token, "Content-Type": "application/json"}
    if params:
        qs = "&".join(k + "=" + quote(str(v), safe="") for k, v in params.items())
        url = url + "?" + qs
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post(url, token, body):
    import urllib.error
    import urllib.request

    headers = {"Cookie": "frontend_token=" + token, "Content-Type": "application/json"}
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8")
        except Exception:
            detail = ""
        log_error("action", "email_report", "http_error", str(e.code) + " " + detail[:300])
        return None


def _newest_report(base_url, token, output_parent_laui, report_title):
    result = _post(
        base_url + "/catalog/search", token,
        {"item_filter": {"item_type": "html_report", "name": report_title,
                         "parent_laui": output_parent_laui}, "pagination": {"per_page": 50}},
    )
    if not result:
        return None
    items = result.get("items", [])
    if not items:
        return None
    items.sort(key=lambda i: i.get("name", ""), reverse=True)
    return items[0]


def _send_smtp(connection, to_addr, subject, body, is_html, attachments):
    smtp_host = connection.get("smtp_host")
    smtp_port = int(connection.get("smtp_port", 587))
    smtp_user = connection.get("smtp_user")
    smtp_password = connection.get("smtp_password")
    from_addr = connection.get("from_addr") or smtp_user
    from_name = connection.get("from_name") or ""
    use_tls = bool(connection.get("use_tls", True))
    use_ssl = bool(connection.get("use_ssl", False))

    if not smtp_host or not smtp_user or not smtp_password:
        log_error("action", "email_report", "bad_smtp_connection", "missing smtp_host/user/password")
        return False

    msg = MIMEMultipart()
    msg["From"] = (from_name + " " + LT + from_addr + GT) if from_name else from_addr
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "html" if is_html else "plain"))

    for att in attachments:
        filename = att.get("filename", "attachment.txt")
        content = att.get("content", "")
        part = MIMEApplication(content.encode("utf-8"), Name=filename)
        part["Content-Disposition"] = 'attachment; filename="' + filename + '"'
        msg.attach(part)

    try:
        if use_ssl:
            server = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30)
        else:
            server = smtplib.SMTP(smtp_host, smtp_port, timeout=30)
            if use_tls:
                server.starttls()
        server.login(smtp_user, smtp_password)
        server.sendmail(from_addr, [to_addr], msg.as_string())
        server.quit()
    except Exception as e:
        log_error("action", "email_report", "smtp_error", str(e))
        return False

    return True


def run(obj, **kwargs):
    token = obj.get("user_access_token", "")
    base_url = BASE_URL

    to_raw = kwargs.get("to")
    recipients = to_raw if isinstance(to_raw, list) else [to_raw] if to_raw else []
    recipients = [r for r in recipients if r]

    smtp_connection = obj.get("connection", {}) or {}
    subject_tag = kwargs.get("subject_tag") or "[LA-Metrics]"
    fmt = str(kwargs.get("attachment_format") or "csv").strip().lower()
    output_parent_laui = kwargs.get("output_parent_laui")
    report_title = kwargs.get("report_title") or "Report"
    report_laui_override = kwargs.get("report_laui")

    raw_days = kwargs.get("days")
    if raw_days in (None, ""):
        days = 7 if fmt == "grid" else 0
    else:
        try:
            days = int(raw_days)
        except (TypeError, ValueError):
            log_error("action", "email_report", "bad_days", "days must be a whole number")
            days = 7 if fmt == "grid" else 0

    if not recipients or not smtp_connection:
        log_error("action", "email_report", "missing_args", "missing to or smtp_connection")
        return False

    report_laui = report_laui_override
    if not report_laui:
        if not output_parent_laui:
            log_error("action", "email_report", "missing_args", "need report_laui or output_parent_laui")
            return False
        report = _newest_report(base_url, token, output_parent_laui, report_title)
        if not report:
            log_error("action", "email_report", "no_report", "no report found under output_parent_laui")
            return False
        report_laui = report["laui"]

    detail = _get(base_url + "/catalog/get", token, params={"item_laui": report_laui})
    markup = detail.get("html", "")

    stamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    subject = subject_tag + " " + report_title

    sent = 0
    for recipient in recipients:
        if fmt == "html":
            if not markup:
                log_error("action", "email_report", "no_html", "report has no html content")
                continue
            ok = _send_smtp(smtp_connection, recipient, subject, markup, True, [])
        elif fmt == "grid":
            rows = _last_n_days(_grid(markup), days)
            if not rows:
                log_error("action", "email_report", "no_grid", "no data grid found in report")
                continue
            body_markup = _build_body(rows, report_title, _span_text(rows, stamp))
            ok = _send_smtp(smtp_connection, recipient, subject, body_markup, True, [])
        else:
            rows = _last_n_days(_grid(markup), days)
            if not rows:
                log_error("action", "email_report", "no_grid", "no data grid found in report")
                continue
            if fmt == "docx":
                content = json.dumps(rows)
                filename = report_title.replace(" ", "_") + ".json"
            else:
                buf = io.StringIO()
                writer = csv.writer(buf)
                for row in rows:
                    writer.writerow(row)
                content = buf.getvalue()
                filename = report_title.replace(" ", "_") + ".csv"
            note = "Report generated " + stamp
            ok = _send_smtp(smtp_connection, recipient, subject, "LeastAction Metrics Desk" + chr(10) + chr(10) + note,
                            False, [{"filename": filename, "content": content}])

        if ok:
            sent += 1
            log_info("action", "email_report", "sent", "sent to " + str(recipient))
        else:
            log_error("action", "email_report", "send_failed", "failed to send to " + str(recipient))

    return sent > 0
'''
}

bashblock = {
    "main.sh": "#!/bin/bash\nset -e\necho \"No extra dependencies required\"\n"
}

action_variables = {
    "to": [],
    "subject_tag": "[LA-Metrics]",
    "attachment_format": "html",
    "days": "",
    "output_parent_laui": "",
    "report_title": "",
    "report_laui": "",
}

# Credentials are never seeded. Attach a connection.leastaction holding
# smtp_host / smtp_port / smtp_user / smtp_password / from_addr (+ optional
# from_name, use_tls, use_ssl) to the action instance on the task.
connection = {}

prompt = (
    "Create an action that emails a published html_report. It finds the newest report under "
    "output_parent_laui matching report_title (or uses report_laui directly), reads its html, and sends "
    "it over SMTP using credentials from the attached connection. attachment_format 'html' forwards the "
    "report's own HTML verbatim as the body; 'grid' re-parses it into one flattened table; 'csv'/'docx' "
    "extract a grid as a file attachment. Returns True when at least one recipient was sent."
)

install_docs = """# LeastActionEmailReport — Install Guide

## Dependencies

None beyond the standard library.

## Connection

Attach a `connection.leastaction` carrying:

    {
      "smtp_host": "smtp.gmail.com",
      "smtp_port": 587,
      "smtp_user": "reports@example.com",
      "smtp_password": "<app password>",
      "from_addr": "reports@example.com",
      "from_name": "LeastAction Reports",
      "use_tls": true
    }

Credentials are supplied by a human through Connections in the app — they are
never seeded from the repo.
"""

guide_docs = """# LeastActionEmailReport — Action Guide

## What it does

Emails a published `html_report` to one or more recipients. Intended as a
**post_action** on the task that generates the report, so the report is sent
the moment it is produced.

## Action variables

| Field | Required | Description |
|---|---|---|
| to | Yes | List of recipient addresses |
| report_title | Yes* | Title to match when finding the newest report |
| output_parent_laui | Yes* | Folder the report is published under |
| report_laui | No | Send this exact report instead of resolving the newest |
| attachment_format | No | html (default for dashboards) / grid / csv / docx |
| days | No | For grid/csv, keep only the last N date columns |
| subject_tag | No | Prefix for the subject line; default [LA-Metrics] |

\\* Either `report_laui`, or both `report_title` and `output_parent_laui`.

## Wiring it as a post_action

`create_task` **replaces** the whole `actions` block, so re-send `pre_actions`
alongside the new `post_actions` or the DAG gate silently disappears.

## Output

Returns `True` when at least one recipient was sent, `False` otherwise. A
failure is logged with the real SMTP error — it never raises.
"""

description = """
Emails a published html_report over SMTP. Resolves the newest report under a folder by title
(or takes an explicit report_laui), reads its html, and sends it as the email body or as a
csv/json attachment. Credentials come from the attached connection, never from the repo.
"""

publisher = "LeastAction"

metadata = {
    "category": "Notification",
    "tags": ["email", "smtp", "report", "html_report", "delivery", "leastaction"],
}

version_details = {
    "version": "0.1.0",
    "core": ["0.*"],
}
