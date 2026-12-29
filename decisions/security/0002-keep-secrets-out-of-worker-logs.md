# 0002: Keep secrets out of the worker logs

**Status:** Open, fix pending
**Date:** 2026-12-29

## Problem

When a worker runs an action, it writes secrets to the log of that action in plain text. Connections are encrypted in the database, but not here.

`execute_action` in `backend/src/core/celery/registry/actions.py` does this in three lines:

| Log line | What it writes |
|---|---|
| `Received action execution request` | The whole action object |
| `Parsing action request with data` | The whole action object again |
| `Starting action execution` | The content of the action's connection |

The action object holds:

- `user_access_token`: the access token of the person the action runs as. It is valid for 72 hours.
- `connection`: the content of the action's connection, with its passwords and keys.
- `task`: for pre and post actions, the task they belong to, with the content of its connection.

This happens on every run on a worker, also when the action succeeds. Anyone who can read the log can use what is in it.

Sync actions are not affected. They log only that the action started, finished or failed, see [Actions 0001](../actions/0001-sync-or-worker.md).

## Proposal

1. Log only the action's name, its id, the session id and the `connection_laui`. Remove the "Parsing" line, it repeats the first one.
2. Add a unit test that runs an action with a made-up token and password, and checks that neither is in the log.
3. Delete the action logs written before the fix, and replace the passwords and keys of connections that were used by actions or by tasks with actions.

Masking known field names in the logger could be added as a second safeguard. It is not enough alone: connections can have any field name, and these lines write the object as text.

## Until it is fixed

- Treat the log folder as secret, and do not share action logs without checking them.
- Do not use production credentials in a connection that is used by an action, or by a task with actions.

## Not covered

An action's own code can still log a secret. The proposal only stops the core from doing it.
