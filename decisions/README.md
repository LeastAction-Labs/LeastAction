# Decisions

Why the code is the way it is, for the people who change it next. The product documentation is in [`docs/`](../docs/) and is shown in the app, so decisions are kept here instead.

## Index

| Decision | Status |
|---|---|
| [Actions 0001: Sync actions run in the API, all others on a worker](actions/0001-sync-or-worker.md) | Accepted |
| [Actions 0002: An action runs as the person who runs it](actions/0002-run-as-the-person-who-runs-it.md) | Accepted |
| [Actions 0003: Do we still need separate UI actions?](actions/0003-do-we-need-ui-actions.md) | Open |
| [Security 0001: Whoever runs an action needs access to its connection](security/0001-check-the-connection-of-an-action.md) | Accepted |
| [Security 0002: Keep secrets out of the worker logs](security/0002-keep-secrets-out-of-worker-logs.md) | Open, fix pending |

## Layout

One folder for each area of the code, one file for each decision:

    decisions/
      README.md                  the index
      actions/                   sync actions, UI actions, task control actions
        0001-sync-or-worker.md
      security/                  who may do what, and how secrets are kept

- Name a folder after the thing it is about, such as `actions`, `staging` or `security`. Create it with its first decision.
- Numbers count up within a folder and are never used again.
- No folders inside these folders. If an area gets too big, split it into two areas.

## Add a decision

Write one when a reasonable person could later ask "why not the other way?". Keep it to one page:

    # 0004: The decision in one sentence

    **Status:** Open | Accepted | Replaced by 0007
    **Date:** YYYY-MM-DD

    ## Problem
    ## Decision
    ## Why
    ## What follows from it

Then add it to the index. Do not rewrite an accepted decision. If it changes, write a new one and set the old one to "Replaced by".
