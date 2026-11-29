# Data Desk Troubleshooting

Match the symptom, then check the cause. Start with the thread itself: its state, its `error`, its cost and its tool calls are on the chat header and in `get_agent_thread`. For the Agent View, see [Data Desk](/path?laui=getting-started-06-ai-07-data-desk&itemtype=doc.file&itemname=Data%20Desk).

---

## Agent runs

| Symptom | Almost certainly | Fix |
|---|---|---|
| The thread goes to `error` at once, with **$0 cost and no reply** | The model call failed before it started. The thread's `error` (hover the state chip) says why: most often an empty or invalid API key, or a model id the provider rejects. | Set the key and model on the `ClaudeApi` connection (or the connection the agent uses). Setup fills the key from `CLAUDE_API_KEY` only when the field is empty. |
| `error` at once, $0, and the agent has **no code** | A `legacy`-engine agent runs its own `run_model` codeblock. An `agent_task` made by hand without one fails before any model call. | Create agents with **Create new agent**, which adds the code, or copy `codeblock` and `bashblock` from the `ClaudeAgent` template. |
| The agent stops part-way and says it ran out of budget | It reached `max_turns`, `max_tool_calls` or the thread's `cost_ceiling_thread_usd`. | Ask it to continue in the same thread, ask for less (Skill Master: a lower depth), or raise the limit on the agent. |
| A tool call fails "not enabled" or "permission" | The agent runs with the permissions of the person who started the thread. That person lacks the tool (**Admin → MCP Access**) or access to the item. | Grant the tool or the item to that person, or start the thread as someone who has them. |
| The agent never offers a tool you expected | The tool is not in the agent's `tool_allowlist`. A tool that is not listed is never offered. | Add it with the gear in the chat header. |

---

## Approvals

| Symptom | Almost certainly | Fix |
|---|---|---|
| The agent says it sent the email or posted the message, but **nothing arrived** | Under `manual_confirmation` (the default) the action is waiting in **Agent actions**. | Approve it there. For an agent nobody watches, see the next row. |
| An agent a connector wakes **does nothing visible** | The same: its actions are queued for a person who is not there. On a `deep`-engine agent, a tool marked `requires_approval` also waits for a decision. | Set `automation_mode: automatic` on that agent. On a `deep`-engine agent, also remove `requires_approval` from the tools its loop depends on. Keep the gates on anything that writes to a third party you want reviewed. |
| Skill Master said it created a skill, but the agent **does not have it** | New skills are proposals. It is waiting in **Agent actions** as "Create skill …". | Approve it; it becomes the target agent's skill. |
| An agent "updated" a skill, but the text **did not change** | The skill is `suggest`: the change is a pending refinement under **Skills**. A `locked` skill refuses changes. | Review the refinement under **Skills**. |
| **Approve & run** is not offered on a step | An earlier step is not done yet, the agent is still running, or you are looking at an older revision of the document. | Finish or fix the earlier step; open the latest revision. |
| A step was marked **failed** | The step's run reported a check that did not pass. The step result says which. | Read the result, then use **Reject with feedback** to have the step revised, or fix the cause and approve it again. |

---

## Connectors and the Inbox

| Symptom | Almost certainly | Fix |
|---|---|---|
| A connected tool produces **no cards** | The sync task in the team's `Automations` folder failed or has not run. | Open the task, read its last run and logs. A token without the right scopes is the usual cause. Slack needs `channels:history` (and `groups:history` for a private channel), and the bot must be in the channel. |
| Slack mentions produce no cards | The connection pulls `mentions`, and the mention is older than an hour when the sync runs. Only recent mentions are read. | Keep the schedule at every 5 minutes for a mention-driven agent. |
| Cards arrive but **no agent runs** | No agent rule matched, or none was set when the tool was connected. Without a rule, cards wait in the Inbox. | Agent rules (a phrase and the agent to run) are set in **Connect a tool**. Connect the tool again with a rule, then delete the old sync task in `Automations` so the source is not synced twice. |
| Several sync tasks are stuck in **`queued_in_redis`** with the same last run time | The backend or a worker restarted while they were queued, and nothing re-queues them. | `reset_task` each one; it runs again on its next schedule. |
| Google or Microsoft sign-in fails with `redirect_uri_mismatch` | The redirect URI registered with the provider does not match `GOOGLE_OAUTH_REDIRECT_URI` or `MICROSOFT_OAUTH_REDIRECT_URI` exactly. | See [Google integration](/path?laui=getting-started-02-installation-04-google-integration&itemtype=doc.file&itemname=Google%20Integration) and [Microsoft integration](/path?laui=getting-started-02-installation-05-microsoft-integration&itemtype=doc.file&itemname=Microsoft%20Integration). |
| The agent **answers with another team's data** | A card search was not scoped to the team, so it read every team's cards. | In the skill, scope card searches with `team_laui` or the team's Requests folder as `parent_laui`. |
| The agent says it **has no access** to data that is already synced into the Inbox | Nothing told it the cards exist. A connector syncing data does not make an agent aware of it. | Add a section to its skill naming the `search_catalog` call and the tags to read. |

---

## Setup and the Book

| Symptom | Almost certainly | Fix |
|---|---|---|
| The Book Index says **only Chapter 14 is installed** | Setup had no access to the full Book. | Set `BOOK_GITHUB_TOKEN` or `BOOK_DIR` and re-run setup. See [Skill Master and the Book](/path?laui=getting-started-06-ai-08-skill-master-and-the-book&itemtype=doc.file&itemname=Skill%20Master%20And%20The%20Book). |
| Setup logs `BOOK_DIR=… holds no Book chapters` | The folder is mounted but has no `NN TOPIC # Title.md` chapter files. | Point `BOOK_DIR` at the checkout's root. |
| The Book clone fails | The token cannot read the repository, or it expired. | Check the token's repository access. Setup prints the error with the token removed. |
| Setup ends with a list of **failed items** | Each line names the item and the error. The rest of setup still ran. | Fix the cause and re-run `docker compose run --rm setup-helper`; it updates items in place. |
| After an upgrade, a connection's key or model **was reset** | It should not be: a re-run keeps every value an existing connection has and fills only empty fields. | Check you are on this release. A key changed in `.env` does not replace one already set; change it on the connection. |
| Every connection fails to decrypt after a reinstall | The master key changed: the keys volume was deleted while the database was kept, or a different `MASTER_KEY` was set in `.env`. | Restore the previous key: the keys volume's `master_key`, or the old `MASTER_KEY` value. A new key cannot read secrets saved with the old one. |
| The backend will not start: `Master key is missing` | `key-init` did not run, or `MASTER_KEY` is set to an empty value somewhere other than `.env`. | Run `docker compose up -d` again so `key-init` runs first, or set `MASTER_KEY`. |
| The UI shows **502 Bad Gateway** right after a rebuild | The backend is still starting. | Wait for `docker compose ps` to show the backend healthy, then reload. |

---

## Checks that a Data Desk install works

1. **Agent View** opens and shows the **Data Desk** team with Skill Master and Data Engineer.
2. The `ClaudeApi` connection has an API key.
3. A new chat with Data Engineer, "hi", ends in `success` with a cost above $0.
4. The team's `Knowledge` folder holds the **Book Index**.
5. In plan mode, Skill Master writes a card with steps, and nothing is created until you approve one.
6. A skill Skill Master proposes appears in **Agent actions**, not under Data Engineer, until you approve it.
