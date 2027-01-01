# 0002: An action runs as the person who runs it

**Status:** Accepted
**Date:** 2026-12-29

## Problem

An action started from the UI, the API or MCP ran with the token of the user who last edited it. The logs named the wrong person. It also meant that somebody who may only view an action could do with it whatever its editor may do.

## Decision

`create_run_action` uses the user of the request. Sync actions always did.

## Why

An action is not a permission. What it can do has to depend on who runs it.

## What follows from it

- An action can now fail for a person who may not change the items it works on, although it worked before. Give that person access to the items. Do not go back to the editor's token.
- Tasks are different and did not change. A schedule has no person behind it, so a task and its pre-, running and post-actions run as the user who last edited the task.
