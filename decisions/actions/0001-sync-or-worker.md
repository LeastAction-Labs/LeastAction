# 0001: Sync actions run in the API, all others on a worker

**Status:** Accepted
**Date:** 2026-12-29

## Problem

`POST /api/v1/action` sends an action to a Celery worker and only answers whether it worked. A page such as the project's Git tab needs the data that an action returns, at once.

## Decision

An action says for itself how it runs, with its field `sync`.

| | `sync: true` | Any other action |
|---|---|---|
| Endpoint | `POST /api/v1/action/sync` | `POST /api/v1/action` |
| Runs in | The API process | A Celery worker |
| Answer | The data that `run()` returned | `true` or `false` |
| Time limit | 20 seconds | The action timeout of the system config |
| `bashblock` | Not run | Run |
| If it raises | Status 422 with `message`, `detail` and `session_id` | `false` |

- In the UI, only `runAction()` in `frontend/src/services/catalog.service.ts` chooses between the two. The **Run Action** button, the UI actions menu and task control actions all use it. Do not choose in a component.
- Both ways take the session id from the header `X-Session-ID` and write their logs under it. The browser creates the id before the run, so the dialog can show the logs even if the run fails.
- An action that cannot do its work raises an exception. It does not return `{"error": ...}`: a worker takes every non-empty value for success, so the error would be lost.
- MCP `run_action` always uses the worker for now. The MCP tools for Git staging use the sync endpoint.

## Why

- A field on the action keeps the core generic. It does not have to know the name of any action or service.
- A second, simpler endpoint was safer than teaching the worker route to return data: tasks depend on its `true` or `false`.

## What follows from it

- A sync action shares the API process. Only mark an action `sync` if it is quick, sets a timeout on each request and uses packages of the backend image.
- The log of a sync action is in `category=ACTION` under `task_laui=no-task-laui`, unless a task was passed. The log of a worker run is in `category=CREATE_ACTIONS`. The log viewer reads both.
