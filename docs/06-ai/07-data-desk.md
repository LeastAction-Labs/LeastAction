# Data Desk — AI Agent Teams (Experimental Preview)

Data Desk runs teams of AI agents inside your LeastAction workspace. An agent works through the same MCP tools you do: it searches the catalog, inspects data, builds operators and tasks, runs them and reads the logs. It runs with the permissions of the person who started it, and the things that change your workspace wait for a person to approve them.

Setup seeds one team, **Data Desk**, with two agents: **Skill Master**, which turns new source data into an approved design, and **Data Engineer**, which owns the pipelines. See [Skill Master and the Book](/path?laui=getting-started-06-ai-08-skill-master-and-the-book&itemtype=doc.file&itemname=Skill%20Master%20And%20The%20Book).

---

## Concepts

| Term | Catalog item | What it is |
|---|---|---|
| **Team** | `folder.agent_team` | A folder that groups agents with their Inbox, Documents, Connections and Automations. |
| **Agent** | `agent_task` | One agent: its skills, model connection, tool allowlist, approval mode and limits. |
| **Skill** | `skill` | Markdown the agent reads as its instructions: its role, your conventions, how to do a job. |
| **Thread** | (agent store) | One conversation with an agent. It runs in the background; you can leave and come back. |
| **Card** | `doc_wiki` | A request in the team's Inbox, or a document in its Documents. Plans are cards too. |
| **Agent action** | `agent_action` | Something an agent asked to do that waits for your approval. |
| **Memory** | `memory` | Facts an agent saved at the end of a turn, used in later threads. |

---

## Opening Data Desk

Choose **Agent View** on the sign-in page, or open `/agents`.

- **Left sidebar:** the teams and their agents, each agent's chats, **Create new agent**, and the **Agent actions** queue.
- **Top bar:** **Memory** and **Skills** for the selected agent, **Mailbox** (the team's Inbox and Documents) and **Config** (the chat).
- **Chat header:** the thread's state and cost, a stop button while it runs, and the gear for tool permissions.

---

## Working with an agent

Select an agent, start a **New chat** and type. The reply streams in while the thread runs on a worker, so you can switch away and come back. You can send another message while a run is going (it is picked up at the next turn) or stop the run; the partial reply is kept. Attach a document with the paperclip. **Past chats** reopens an earlier thread.

### Plan mode

Turn on **Plan** in the message box before you send. In plan mode the agent does not act. It writes a design document as a card in the team's Inbox, with a `## Step N` section for each part it would build, and the steps appear beside the chat:

- **Approve & run** starts a run that builds that one step. The agent reports the step done or failed, with what it created and what it checked.
- **Approve remaining** queues every remaining step to run in order. A failed step stops the rest.
- **Reject with feedback** sends your comment back, and the agent revises the document.

Only a person can approve a step. A later step shows what it is waiting on until the steps before it are done.

---

## What waits for your approval

| What the agent does | Where it waits | Controlled by |
|---|---|---|
| Builds a step of a plan | The plan's steps panel | Always a person |
| Creates a new skill | **Agent actions** | Always queued; the new skill is never created directly |
| Changes an existing skill | **Skills**, as a pending refinement | The skill's `learning_mode` (below) |
| Runs an action (`run_action`: email, Slack, webhooks) | **Agent actions** | The agent's `automation_mode` |
| Calls a tool marked `requires_approval` | The chat, as an approve or reject prompt | The agent's `tool_allowlist`. Enforced by the `deep` engine only; the `legacy` engine, which the Data Desk agents use, ignores it. |

Click a waiting action to review it. It opens the Inbox item it belongs to, with exactly what will run, or the chat that queued it when there is no Inbox item. From there:

- **Approve** runs it as shown. **Decline** drops it.
- **Request changes** sends your comment to the agent in the same chat. The action is declined, and the agent revises it and queues a new one.
- **Open full chat** shows the whole conversation.

Each action has a link, `/agents?action=<laui>`, that opens the same view. The agent is given the link when it queues an action, so it can pass it on. Set `APP_PUBLIC_URL` so the link points at your address.

`automation_mode` is `manual_confirmation` by default: every action waits for you to approve or decline it. With `automatic`, actions run straight away. Use that only for an agent nobody sits in front of (one a connector wakes, below), and keep its tool allowlist tight.

### Groups an agent may post to without approval

An agent under `manual_confirmation` can still post to chat groups you list, for example to send a review link to your data team. Open the gear in the chat header and, under **External actions**, add the action (`SlackPostMessage`), the Slack connection and the **channel ID**. Slack shows the ID in the channel's details.

- A post goes out at once only when the action, connection and channel ID all match. Every other action, and every other channel, still waits.
- Nobody checks these messages first, so list internal groups only.
- The agent is told which groups it may use. Say *when* to post in its skill.
- An agent cannot change this list, its `automation_mode` or its `tool_allowlist`, and cannot overwrite the action or connection of a listed group.

The list is stored on the agent as `auto_approve_posts`.

A skill's `learning_mode` decides what happens when an agent proposes a change to it:

| `learning_mode` | Effect |
|---|---|
| `locked` | The change is refused. |
| `suggest` | A pending refinement appears under **Skills** for you to edit, approve or reject. |
| `auto` | Applied at once, with a record kept. |
| `auto_silent` | Applied at once, no record. |

The Data Desk skills are `locked` (the operating guide and the pipeline skill template) or `suggest` (everything else).

---

## Agent settings

Open an agent from its team folder in the developer view, or use the gear in the chat header for tools and subagents.

| Field | Default | Meaning |
|---|---|---|
| `connection_laui` | `ClaudeApi` | The model connection. The model and API key are set on the connection. |
| `skill_laui`, `skill_lauis` | — | The role skill and the other skills, read in order. Skills created under the agent are read too. |
| `tool_allowlist` | none | The MCP tools the agent may use. A tool that is not listed is never offered. No allowlist means every tool the user may use. |
| `engine` | `legacy` | `legacy` runs the chat loop. `deep` adds planning with todos, subagents, and hard approval gates (`interrupt_when`). |
| `automation_mode` | `manual_confirmation` | See above. |
| `max_turns`, `max_tool_calls` | 50, 100 | Limits per run. When they run out, the agent finishes with what it has. |
| `cost_ceiling_thread_usd` | none | A cost cap across the whole thread. The seeded agents use $5. |
| `tool_timeout_seconds`, `max_wall_seconds` | 120, 1800 | Time limits per tool call and per run. |
| `auto_memory_enabled` | true | Save facts at the end of a turn and read them in later threads. |

Setup runs again on every upgrade. It does not change an agent that already exists, or the text of a skill that is not `locked`, so your settings and your filled-in skills survive.

### Creating an agent

**Create new agent** in the sidebar creates an `agent_task` in a team that runs on Claude through the `ClaudeApi` connection. Give it a name, a role skill and any other skills, then choose its tools with the gear in the chat header.

---

## Connecting tools

In **Mailbox**, **Connect a tool** links an outside system to the team. It saves a connection in the team's `Connections` folder and a sync task in its `Automations` folder, then runs the first sync.

| Connector | Brings in | Lands in |
|---|---|---|
| Slack | Channel messages, or only messages that mention the bot | Inbox |
| GitHub | Issues and pull requests | Inbox |
| Gmail | Email | Inbox |
| Jira | Issues | Inbox |
| Google Drive | Documents | Documents |
| OneDrive | Documents | Documents |
| OneDrive (Document Storage) | A place to save files the agents write | — |

Pick a schedule (every 5 minutes to daily, or manual) and, optionally, **agent rules**: when a synced card's text contains a phrase, that agent is run on it. Without a rule, cards wait in the Inbox for a person.

Google and Microsoft connectors sign in with OAuth, which an administrator sets up once: see [Google integration](/path?laui=getting-started-02-installation-04-google-integration&itemtype=doc.file&itemname=Google%20Integration) and [Microsoft integration](/path?laui=getting-started-02-installation-05-microsoft-integration&itemtype=doc.file&itemname=Microsoft%20Integration). Slack, GitHub and Jira take a token in the form.

An agent a connector wakes runs with nobody watching. Actions it takes under `manual_confirmation` wait in Agent actions until someone approves them.

---

## Memory

At the end of a turn an agent may save durable facts ("the students table has 25 rows now") as `memory` items in its folder. They are read at the start of later threads. Browse and delete them from **Memory** in the top bar. Turn this off with `auto_memory_enabled: false`.

---

## Permissions

An agent runs with a token for the person who started the thread. Everything in [MCP access control](/path?laui=getting-started-06-ai-05-mcp&itemtype=doc.file&itemname=MCP) applies: the tools an admin disabled for that person are disabled for the agent, and it can read and change only what that person can. The tool allowlist narrows that further. It never widens it.

---

## Where things live

| What | Where in the catalog |
|---|---|
| The Data Desk team | `ai/Data Desk` in the setup project |
| Agents and their approved skills | Inside the team folder; a skill created under an agent is that agent's |
| Requests and plans | The team's Inbox |
| The Book and other documents | The team's `Knowledge` folder |
| Connections and sync tasks | The team's `Connections` and `Automations` folders |
| Memory | The agent's folder |

---

## Related

- [Skill Master and the Book](/path?laui=getting-started-06-ai-08-skill-master-and-the-book&itemtype=doc.file&itemname=Skill%20Master%20And%20The%20Book) — onboarding new source data
- [Data Desk troubleshooting](/path?laui=getting-started-06-ai-09-data-desk-troubleshooting&itemtype=doc.file&itemname=Data%20Desk%20Troubleshooting) — symptoms and fixes
- [Skills](/path?laui=getting-started-06-ai-03-skills&itemtype=doc.file&itemname=Skills) — writing skills
- [MCP](/path?laui=getting-started-06-ai-05-mcp&itemtype=doc.file&itemname=MCP) — the tools agents use
