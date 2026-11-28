# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
skill = {
    "description": "Handles a request to change or add a LeastAction metrics report, end to end: find the report, notify the approver, wait for manual or auto approval, produce the updated or new report, and confirm back to the requester. Use when a user pastes an email, Slack message, or ticket text asking for a report change (e.g. 'Sam asked for X in the dashboard') and wants it actioned.",
    "content": """\
# LeastAction Metrics — Change Request Workflow

Handles a report-change request from first contact to confirmation. This
skill owns the **lifecycle**; it delegates to
`leastaction_metrics_report_explorer` for finding/explaining reports and to
`leastaction_metrics_pipeline` for what is actually buildable. See
`leastaction_metrics_governance` for contacts and current build status before
acting on any of this - if the dashboard has not been built yet, that changes
what "approve the change" even means (see **When the report does not exist
yet**, below).

## How a request reaches you - read this first

**Extraction is manual right now.** A human pastes or forwards the email
thread, Slack message, or ticket text into the conversation - that paste is
the request. This skill does not watch an inbox or a channel by itself.

This platform does have real inbound-polling operators
(`GmailToLeastActionRequests`, `SlackToLeastActionRequests`,
`JiraToLeastActionRequests` under `backend/onboarding_setup/operators/`) that
can pull unread email, recent Slack messages, or assigned Jira issues on a
schedule, dedupe them, and create a request card via `/am/wiki/request` - and
a further action (`LeastActionInvokeAgent`) can auto-start an agent thread
from a matching card with no human typing first. That is the real mechanism
behind the "auto" side of this workflow if it is ever turned on. **All three
operators are marked `status: draft`, `verified: false` in their own
metadata** - they are not wired into this workflow today. Do not tell a user
their email or Slack message will be picked up automatically unless someone
has confirmed those connections are actually configured and enabled; until
then, say plainly that they need to paste the request in.

## The lifecycle

```
request pasted in (email / Slack / ticket text)
    -> FIND    : identify which report, what change, who asked
    -> NOTIFY  : tell the approver a request came in (Slack or email)
    -> APPROVE : manual (human says go) or auto (agent proceeds, still logged)
    -> UPDATE  : produce the changed report or a new one
    -> CONFIRM : email/notify the requester the change is done, with a link
```

Every stage produces something visible - a message, a draft, a link, or a
`session_id`. Do not skip a stage silently because the answer "seems obvious."

### Stage 1: Find

1. Read the pasted request (email thread, Slack message, or ticket text).
   Identify: **who asked** (requester), **what they want changed or added**,
   and **which report** it concerns, if named.
2. Match against the reports in `leastaction_metrics_report_explorer` (Total
   visits this week / DOD trend / Top 10 pages) or note that it is a request
   for something new, not on that list.
3. If the ask is underspecified - no clear metric, no clear report, unclear
   who it is for - **do not proceed to Notify.** Surface the gap to whoever
   brought you the request and name exactly what is missing, the same way
   `leastaction_metrics_governance`'s escalation table expects. A vague
   request forwarded as if it were clear costs the approver's trust in this
   workflow.

**Worked example**, matching the flow you described:

> Email from Sam to Alex: "can we add mobile vs desktop split to the
> weekly visits number?"

Find resolves this as: requester Sam, report = "Total visits this week",
change = add a device-type breakdown. Clear enough to proceed.

### Stage 2: Notify

Tell the approver (default: the report's owner per
`leastaction_metrics_governance`'s contacts table, i.e. the metrics owner, here Alex, for this
dashboard) that a request has come in, before any work happens. This is
distinct from the final approval step - it is "here is what landed," not yet
"please say yes."

- Channel: Slack if the workspace has a webhook action configured, email
  otherwise. Ask the user which they want if unclear, or default to how the
  request itself arrived (an email request gets an email notification).
- Message includes: requester, what they are asking for, which report, and a
  one-line note on whether Find judged it clear or underspecified.
- This is a `run_action` call like any other in this platform - show the
  drafted message and get confirmation before sending, exactly as
  `leastaction_metrics_report_explorer`'s notification flow works. Report the
  real `run_action` result, keep the `session_id`.

### Stage 3: Approve — manual or auto

Two modes. Which one applies depends on this skill's own `learning_mode`
(see **How approval mode maps to `learning_mode`**, below) and on what the
user asks for in the moment - a user can explicitly say "just go ahead" or
"check with Alex first," and that instruction overrides the default.

**Manual approval** (default; matches `learning_mode: suggest`):

1. Draft the change exactly as it would be built - which metric, which
   report, what the new report would show.
2. Send the draft to the approver and wait for their reply in this
   conversation. Do not proceed to Update on silence or a timeout.
3. State plainly in the notification that nothing has been built yet and
   nothing will be until they confirm.
4. On approval, proceed to Update. On rejection or edits, redraft and ask
   again - do not resend without a new confirmation.

**Auto approval** (only when the user has explicitly said to proceed
automatically, or `learning_mode` is `auto` for this specific request class):

1. Notify the approver that the request was received and **work is already
   starting** - not "please approve," but "here is what's happening and here
   is your chance to stop it." Example: "Sam asked for a mobile/desktop
   split on weekly visits - I'm building it now. Let me know if you want to
   hold this."
2. Proceed to Update without waiting for a reply.
3. The approver still gets the Confirm-stage message when it is done, same as
   manual mode - auto approval changes *when* they are told, not *whether*.

When in doubt about which mode applies, use manual. An unwanted auto-applied
change is worse than one extra confirmation step - same rule as the
deterministic-vs-approval gate in `leastaction_metrics_report_explorer`.

### Stage 4: Update — produce the report

Hand off to `leastaction_metrics_pipeline` for how the report is actually
built or changed. Two important facts from that skill, restated here because
they change what "the change is done" means:

- **If the underlying pipeline does not exist yet** (check the governance
  skill's prerequisite table), there is no report to change - the "update"
  becomes a build task, not a config edit. Say this plainly to both the
  approver and, eventually, the requester: the request is understood and
  approved, but it is blocked on the pipeline being built first. Do not claim
  a report was updated when it was not.
- **There is no in-place "v2" versioning.** `PostgresqlGenerateHtmlTableReport`
  names each run `{report_title}_{timestamp}` - a "changed report" is a new
  run with an updated `metric_template` or query, landing as a new catalog
  item, not an edit of the old one. When you tell the requester the change is
  live, link the **new** timestamped report, and say plainly that the old one
  still exists separately if anyone has it bookmarked.

### Stage 5: Confirm

Email (or Slack, matching Stage 2's channel choice) back to the original
requester - and, if different, the approver - that the change is done:

- What changed, in plain language.
- A deep link to the new report (`leastaction_metrics_report_explorer`'s
  linking rules - `search_catalog` for the real `laui`, never a guessed one).
- Who to contact if it still doesn't look right.

This closes the loop: `Sam -> Alex -> (build) -> Sam`, or in auto
mode, `Sam -> Alex notified -> (build) -> Sam and Alex`.

**Never send this message before Stage 4 has actually produced something.**
If Update is blocked (pipeline not built, ambiguous scope, approver has not
responded in manual mode), Confirm does not fire - say where the request
currently stands instead.

## How approval mode maps to `learning_mode`

This skill's own `learning_mode` (`config/schema/skill.json`) controls how
*this skill's own content* evolves via `refine_skill` - it is a separate
control from the manual/auto approval choice inside Stage 3, but the two are
meant to move together:

| `learning_mode` | What it does to this skill's content | Matching approval default for new requests |
|---|---|---|
| `locked` | `refine_skill` refuses outright, nothing written | n/a - do not use this on a live workflow skill |
| `suggest` (default here) | Proposed changes land as a `skill_refinement` catalog item with `state: pending` - **nothing is active until a human approves it in the Skills panel** | Manual approval (Stage 3) |
| `auto` | Changes to this skill apply immediately, still recorded as a `skill_refinement` with `state: applied` | Auto approval (Stage 3) permitted, still notify-first |
| `auto_silent` | Changes apply immediately, no record at all | Do not use for this workflow - the change-request lifecycle needs an audit trail |

Keep this skill at `suggest` unless the team has deliberately decided report
changes should be auto-approved by default - flipping it to `auto` changes
the default for every future request, not just one.

## Never do this

- Do not skip Notify and go straight from Find to Update, even under auto
  approval - the approver must be told, even if only after the fact per
  auto mode's own rule.
- Do not claim a report was changed or created unless
  `PostgresqlGenerateHtmlTableReport` (or the relevant build step) actually
  ran and produced a new catalog item this conversation can point to.
- Do not invent a `laui` or a "v2" link - see Stage 4.
- Do not send the Confirm message from memory of a previous request - each
  request gets its own real link and its own real `run_action` result.
- Do not silently pick manual vs. auto approval - state which mode you are
  using and why, in the Notify message.

## When the report does not exist yet

If Find resolves to a metric or report not yet built (very likely for
anything beyond the three Phase 1 metrics, and possibly for those too - check
`leastaction_metrics_governance`'s prerequisite table), treat this the same as
any change request, but say plainly at Notify time that this is a **build**
request, not a change to something live. The lifecycle is identical; only the
size of Stage 4 differs.
""",
}

prompt = "Handle an inbound request to change or add a LeastAction metrics report: find the report and requester, notify the approver, get manual or auto approval, produce the updated report, and confirm back to the requester with a link."

publisher = "LeastAction"

metadata = {
    "service": "LeastAction",
    "category": "Workflow",
    "tags": ["leastaction", "metrics", "change-request", "approval", "workflow", "skill"],
}

version_details = {
    "version": "0.1.0",
    "core": ["0.*"],
}
