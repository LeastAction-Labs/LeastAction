# 0003: Do we still need separate UI actions?

**Status:** Open. Nothing is removed for now.
**Date:** 2026-12-29

## Problem

There are three ways to run an action by hand. Now that a sync action can answer a page directly, do we need all of them?

| Way | Where the variables come from |
|---|---|
| **Run Action** on the action | The action's sample variables, in a form |
| UI actions: `uiActions` in a config | The config, the open folder and the selected items, in a form |
| Task control actions: `taskControlActions` in a config, or actions in the workflow | Only the selected tasks, no form |

## What we know

- They differ in where the button is and how the form is filled, not in how the action runs. Since [0001](0001-sync-or-worker.md) all three run through the same function and show the same result and logs.
- So `sync` does not replace UI actions. It replaces the worker behind them, and only for quick actions.
- A worker is still needed for actions that take longer than 20 seconds, install packages with `bashblock`, or must not share the API process.

## Plan

1. **Done:** one function to run an action, and one dialog for its result and logs.
2. Measure the actions that people run by hand, such as `LeastActionCancelTask` and `LeastActionRunTask`. Mark those `sync` that always finish within a few seconds.
3. Try to merge `uiActions` and `taskControlActions` into one list, in which an entry says whether it needs selected tasks and whether it shows a form. Existing configs have to keep working.
4. Then decide here what can be removed.

## Decide when

Step 2 has shown which actions still need a worker, or somebody wants to add a fourth way to run an action.
