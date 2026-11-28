# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Gmail send — send an email / reply in a thread, with optional Word attachments
(a SYNC action → true/false).

The sending half of the Gmail write-back. Because this is outward-facing, the Gmail
skill enforces draft-then-confirm: the agent drafts with GmailCreateDraft and only calls
this after the user explicitly approves. Sends into the original thread when `thread_laui`
is given so the reply lands in place.

`documents` (optional) generates a Word (.docx) file per entry IN MEMORY and attaches it —
so the agent can email a generated letter/memo without any file ever touching disk (the
task-worker and action-worker don't share a filesystem, so passing a path would not work).
Each entry is {filename, title?, content, template_laui?}; `content` is a small HTML subset
(h1/h2/h3, p, ul/li, strong/em, br) — what the in-app Word-like editor emits — and falls
back to a markdown-ish plain-text reading. `template_laui` starts the doc from an uploaded
firm-letterhead .docx (fetched by laui from the AM catalog).

Auth is Google OAuth: the connection holds only a refresh token (JSON blob under
`google_auth`); this action mints a live access token via the AM
`/connectors/oauth/google/token` endpoint (authorized by the action's
user_access_token), so the client secret never reaches the worker. Reads
`thread_laui`, `to`, `subject`, `body`, `documents` from action_variables.
"""
codeblock = {"main.py": '''
import base64
import json
import re
from email.message import EmailMessage
from html.parser import HTMLParser
from io import BytesIO

import requests

from src.core.am.config import AMConfig
from src.common.logger.logger import log_error, log_info

_GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
_DOCX_MIME = "vnd.openxmlformats-officedocument.wordprocessingml.document"


def _access_token(connection, action_object):
    auth = connection.get("google_auth")
    if isinstance(auth, str):
        auth = json.loads(auth or "{}")
    refresh_token = (auth or {}).get("refresh_token")
    if not refresh_token:
        return None
    base = AMConfig().api_client_base_url.rstrip("/")
    token = action_object.get("user_access_token")
    r = requests.post(
        base + "/am/connectors/oauth/google/token",
        json={"refresh_token": refresh_token},
        cookies={"frontend_token": token}, timeout=20,
    )
    if r.status_code != 200:
        log_error("action", "run", "google_refresh_failed", str(r.status_code) + " " + r.text[:160])
        return None
    return r.json().get("access_token")


def _fetch_template(template_laui, action_object):
    """Fetch an uploaded letterhead .docx (base64 on a catalog item) by laui, via the
    AM endpoint, authorized with the same frontend_token cookie as the token mint."""
    if not template_laui:
        return None
    base = AMConfig().api_client_base_url.rstrip("/")
    token = action_object.get("user_access_token")
    try:
        r = requests.get(
            base + "/am/doc_template/" + str(template_laui),
            cookies={"frontend_token": token}, timeout=20,
        )
        if r.status_code != 200:
            log_error("action", "run", "template_fetch_failed",
                      str(r.status_code) + " " + r.text[:160])
            return None
        b64 = (r.json() or {}).get("template_docx_base64")
        return base64.b64decode(b64) if b64 else None
    except Exception as e:
        log_error("action", "run", "template_fetch_error", str(e))
        return None


class _DocxHtml(HTMLParser):
    """Render a small HTML subset (h1/h2/h3, p, ul/li, strong/b, em/i, br) into a
    python-docx document. Unknown tags fall through as plain paragraphs."""

    def _new_para(self, style=None):
        self.para = self.doc.add_paragraph(style=style) if style else self.doc.add_paragraph()

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3"):
            self.para = self.doc.add_heading(level=int(tag[1]))
        elif tag == "p":
            self._new_para()
        elif tag == "li":
            self.bullet = True
            self._new_para(style="List Bullet")
        elif tag in ("strong", "b"):
            self.bold = True
        elif tag in ("em", "i"):
            self.italic = True
        elif tag == "br":
            if self.para is not None:
                self.para.add_run().add_break()

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3", "p", "li"):
            self.para = None
            self.bullet = False
        elif tag in ("strong", "b"):
            self.bold = False
        elif tag in ("em", "i"):
            self.italic = False

    def handle_data(self, data):
        text = data.strip("\\n")
        if not text.strip():
            return
        if self.para is None:
            self._new_para()
        run = self.para.add_run(text)
        run.bold = self.bold
        run.italic = self.italic


def _render_plain(doc, content):
    """Fallback for non-HTML content: markdown-ish plain text."""
    for raw in (content or "").split("\\n"):
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("### "):
            doc.add_heading(line[4:], level=3)
        elif line.startswith("## "):
            doc.add_heading(line[3:], level=2)
        elif line.startswith("# "):
            doc.add_heading(line[2:], level=1)
        elif line.lstrip().startswith(("- ", "* ")):
            doc.add_paragraph(line.lstrip()[2:], style="List Bullet")
        else:
            doc.add_paragraph(line)


def _render_docx(title, content, template_bytes=None):
    from docx import Document

    doc = Document(BytesIO(template_bytes)) if template_bytes else Document()
    if title:
        doc.add_heading(str(title), level=0)
    if content and re.search(r"<[a-z!/][^>]*>", content, re.I):
        parser = _DocxHtml()
        parser.doc = doc
        parser.para = None
        parser.bold = False
        parser.italic = False
        parser.bullet = False
        parser.feed(content)
        parser.close()
    else:
        _render_plain(doc, content)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _raw(to, subject, body, documents, action_object):
    msg = EmailMessage()
    if to:
        msg["To"] = str(to)
    msg["Subject"] = str(subject or "")
    msg.set_content(str(body or ""))
    for i, d in enumerate(documents or []):
        if not isinstance(d, dict):
            continue
        filename = str(d.get("filename") or ("document_" + str(i + 1) + ".docx"))
        if not filename.lower().endswith(".docx"):
            filename += ".docx"
        template_bytes = _fetch_template(d.get("template_laui"), action_object)
        docx_bytes = _render_docx(d.get("title"), d.get("content") or "", template_bytes)
        msg.add_attachment(docx_bytes, maintype="application", subtype=_DOCX_MIME,
                           filename=filename)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")


def run(least_action_action_object, **kwargs):
    to = kwargs.get("to")
    subject = kwargs.get("subject")
    body = kwargs.get("body")
    thread_laui = kwargs.get("thread_laui")
    documents = kwargs.get("documents") or []
    if isinstance(documents, str):
        try:
            documents = json.loads(documents)
        except Exception:
            documents = []
    connection = least_action_action_object.get("connection", {}) or {}
    if isinstance(connection, str):
        connection = json.loads(connection)
    if not (to and body):
        log_error("action", "run", "missing_input", "need to + body to send")
        return False

    access_token = _access_token(connection, least_action_action_object)
    if not access_token:
        log_error("action", "run", "no_token", "could not obtain a Google access token")
        return False

    try:
        raw = _raw(to, subject, body, documents, least_action_action_object)
    except Exception as e:
        log_error("action", "run", "docx_build_failed", str(e))
        return False
    message = {"raw": raw}
    if thread_laui:
        message["threadId"] = str(thread_laui)
    try:
        resp = requests.post(
            _GMAIL + "/messages/send",
            json=message,
            headers={"Authorization": "Bearer " + str(access_token),
                     "Content-Type": "application/json"}, timeout=30,
        )
    except Exception as e:
        log_error("action", "run", "gmail_request_failed", str(e))
        return False
    if resp.status_code in (200, 201):
        log_info("action", "run", "sent",
                 "Sent Gmail message to " + str(to) + " thread=" + str(thread_laui)
                 + " attachments=" + str(len(documents)))
        return True
    log_error("action", "run", "gmail_error", str(resp.status_code) + " " + resp.text[:200])
    return False
'''}

bashblock = {"main.sh": "#!/bin/bash\nset -e\necho \"GmailSendReply: installs python-docx (ships in the backend image).\"\npip install python-docx\n"}

action_variables = {"thread_laui": "", "to": "", "subject": "", "body": "", "documents": []}

# Sample creds (resolved from a connection.gmail at run time; documentation only).
connection = {
    "google_auth": "",
}

prompt = (
    "Create a synchronous action that sends a Gmail message / reply, optionally with Word (.docx) attachments, "
    "and returns true/false. Auth is Google OAuth: read the refresh token from the connection's google_auth JSON "
    "blob and mint a live access token by POSTing it to /am/connectors/oauth/google/token (authorized by the "
    "action's user_access_token). Read thread_laui, to, subject, body, documents from action_variables. For each "
    "documents entry {filename, title?, content, template_laui?} render a .docx in memory with python-docx "
    "(content is a small HTML subset, markdown-ish fallback; template_laui fetches an uploaded letterhead .docx "
    "by laui from /am/doc_template) and attach it. Build an RFC-2822 message, base64url-encode it, and POST "
    "{raw, threadId} to gmail/v1/users/me/messages/send so the reply lands in the original thread. Return True on "
    "200/201 else False. No async, no threading; never raise — return False on any error."
)

description = """
Sends a Gmail message / reply into a thread, optionally attaching generated Word (.docx) documents (a synchronous
write-back action → true/false). Documents are rendered in memory with python-docx from an HTML-subset body (the
in-app editor's output), optionally starting from an uploaded firm-letterhead template. The sending half of the
Gmail write-back; the Gmail skill enforces draft-then-confirm, only calling this after explicit user approval.
Auth is Google OAuth via the connection's refresh token + the AM token endpoint. Reads thread_laui/to/subject/body/
documents from action_variables.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "Gmail",
    "category": "Connectors",
    "tags": ["gmail", "google", "email", "send", "reply", "write-back", "action", "oauth",
             "docx", "attachment", "word"],
}
