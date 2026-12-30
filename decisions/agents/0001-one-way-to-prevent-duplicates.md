# 0001: One way to prevent duplicates

**Status:** Open
**Date:** 2026-12-30

## Problem

Nothing in the platform stops the same thing from being done twice. It came up with agent approvals, but it applies to anything that sends, creates or runs something:

| Where | How a duplicate happens |
|---|---|
| Agent approvals | An agent queues the same action twice in one chat. Each call makes its own `agent_action`, so a person sees two identical approvals. |
| Messages to a group | A worker job is retried after the message was sent, or an agent posts the same update again. |
| Actions in general | A retry runs an action again although the first run did its work. |

A fix for each place would give us several half-solutions, so we want one that any of them can use.

## Decision

None yet. Until there is one, no duplicate check is built for approvals or messages.

## To decide

1. **What counts as the same?** The same id (one message for each approval), the same content (tool and arguments), or a key the caller chooses.
2. **For how long?** Forever, for a time window, or while the first one is still pending.
3. **Where is it stored?** On the item itself, or in a store of its own that any code can ask.
4. **What happens to the second one?** Drop it, return the first result, or ask a person.
5. **What if the first one failed halfway?** Claiming before sending can lose a message. Claiming after sending can send it twice.

## Starting points

- Each `agent_action` is a record of its own. For a message about an approval, its id is enough as the key.
- Comparing only the text of a message is not safe: two different approvals can have the same wording.
- A change request creates a new `agent_action` on purpose. That is not a duplicate.
