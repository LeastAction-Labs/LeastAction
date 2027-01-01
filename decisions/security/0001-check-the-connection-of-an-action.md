# 0001: Whoever runs an action needs access to its connection

**Status:** Accepted
**Date:** 2026-12-29

## Problem

Someone could run an action with a connection they can't open.

`POST /api/v1/action` with an `item_laui` checked that the person may view the action, but not the `connection_laui` sent with it. The action then got the content of that connection, including its secrets. Saving a task had the same gap: the connections of its attached actions were not checked.

## Decision

A person needs **view** access to every connection they hand to an action. Without it the API answers 403 and nothing is sent to a worker.

| Way to use a connection | Checked |
|---|---|
| `POST /api/v1/action`: worker actions from the UI, and MCP `run_action` | When it runs |
| `POST /api/v1/action/sync` | When it runs |
| `POST /api/v1/task`: the task's connection and those of its attached actions | When the task is saved |

The check is in `validate_access_for_create_run` in `backend/src/core/api/dependencies.py`.

## Why

- A connection has permissions of its own. Being allowed to see an action must not open every connection.
- Both ways to run an action follow the same rule, see [Actions 0001](../actions/0001-sync-or-worker.md).
- The check is not in `find_item`. That looks up the person's permission and puts it on the item, but does not refuse, and the core also uses it where no check is wanted.

## What follows from it

- A person who runs an action with a connection that was never shared with them now gets a 403. Share the connection with them.
- The same goes for saving a task whose attached actions use such a connection.
- Tasks that were saved before keep running. Their connections are not checked again when they run.
- A new way to run an action has to do this check as well.
