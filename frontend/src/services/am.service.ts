/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { CORE_BACKEND_URL } from '@/config/urls';

import { httpJson } from './api';
import { createCatalogItem, getCatalogItemById, searchCatalogItems } from './catalog.service';

const AM_URL = `${CORE_BACKEND_URL}/api/v1/am`;

export type ThreadState =
  | 'scheduled'
  | 'running'
  | 'suspended'
  | 'idle'
  | 'awaiting_handover'
  | 'cost_halted'
  /** Out of turns/tool calls, parked mid-run awaiting a raise-or-stop decision. */
  | 'limit_halted'
  | 'cancelled'
  | 'error'
  | 'success';

export interface RunAgentTaskResponse {
  thread_laui: string;
  session_id: string;
  state: ThreadState;
  celery_task_id?: string;
}

/** Structured detail on a role="tool" activity turn — set by the deep engine's
 *  astream mirroring; absent for every other role and for the legacy engine. */
export interface TranscriptTurnMeta {
  kind?:
    | 'tool_call'
    | 'tool_result'
    | 'todos'
    | 'subagent_start'
    | 'subagent_end'
    | 'approval_request'
    | 'approval_decision'
    | 'cost_limit_prompt'
    | 'cost_limit_decision'
    | 'limit_prompt'
    | 'limit_decision'
    | 'reasoning'
    | 'clarify';
  subagent?: string | null;
  /** id of the `task` delegation this turn belongs to (the delegation's
   *  tool-call id). Lets the UI tell a subagent's repeated delegations apart
   *  instead of merging every run to the same subagent into one. Absent on
   *  threads recorded before this was added — the UI falls back to splitting on
   *  each subagent_start turn. */
  delegation?: string | null;
  tool?: string;
  args?: Record<string, unknown>;
  todos?: { content: string; status: 'pending' | 'in_progress' | 'completed' }[];
  description?: string;
  result?: string;
  /** reasoning: a reasoning model's thinking trace (Qwen 3 on Bedrock, Claude
   * extended thinking). Separate from the answer, which stays in `content`. */
  text?: string;
  decision?: 'approve' | 'reject' | 'continue' | 'stop';
  actions?: { tool: string; args?: Record<string, unknown>; description?: string }[];
  /** subagent_start: the delegation's tool-call budget (UI progress "n/budget"). */
  budget?: number | null;
  /** assistant turns: the answer was cut short by a tool-call/step limit. */
  limit_reached?: boolean;
  /** cost_limit_prompt: the ceiling that was hit and the amount spent so far. */
  ceiling?: number;
  spent?: number;
  /** limit_prompt: which run limit was hit, its value, and a sensible raise. */
  reason?: 'turns' | 'tool_calls';
  limit?: number;
  suggested_extra?: number;
  extra_turns?: number;
  extra_tool_calls?: number;
  /** clarify: points the agent wasn't confident enough to decide on its own —
   *  rendered as a `ClarifyQuestionsCard`. `title` overrides the card's default
   *  heading. */
  questions?: import('@/components/am/ClarifyQuestionsCard').ClarifyItem[];
  title?: string;
}

export interface TranscriptTurn {
  thread_laui: string;
  turn_index: number;
  role: 'user' | 'assistant' | 'system' | 'tool';
  content: string;
  session_id: string;
  cost_usd: number;
  created_at: string;
  meta?: TranscriptTurnMeta | null;
}

/** One tool call a deep-engine thread is paused on, awaiting a human decision. */
export interface PendingApproval {
  tool: string;
  args?: Record<string, unknown>;
  description?: string;
}

export interface ThreadView {
  laui: string;
  agent_task_laui: string;
  state: ThreadState;
  turns: TranscriptTurn[];
  total_cost_usd: number;
  updated_at?: number;
  pending_approvals: PendingApproval[];
  /** Skills this thread's last run loaded. Empty until the first turn starts —
   *  callers should fall back to the agent's configured skills until then. */
  skill_lauis?: string[];
  /** Documents the user attached to this conversation — given to the run, not
   *  produced by it, so they carry no `created_by_thread_laui`. */
  source_wiki_lauis?: string[];
  /** Why the run failed, when state is 'error'. Absent otherwise. */
  error?: string | null;
}

/** Approve or reject a queued external agent action. The API accepts both the
 *  action id and decision in one request body. */
export async function resolveAgentAction(
  actionLaui: string,
  decision: 'approve' | 'reject',
  message?: string,
): Promise<{ action_laui: string; status: string }> {
  return httpJson(`${AM_URL}/agent_action`, {
    method: 'POST',
    body: { agent_action_laui: actionLaui, decision, message },
  });
}

/** Approve a queued external action — replays the exact captured tool call. */
export async function approveAgentAction(
  actionLaui: string,
): Promise<{ action_laui: string; status: string }> {
  return resolveAgentAction(actionLaui, 'approve');
}

/** Decline a queued external action — it never runs (status 'rejected'). */
export async function rejectAgentAction(
  actionLaui: string,
): Promise<{ action_laui: string; status: string }> {
  return resolveAgentAction(actionLaui, 'reject');
}

/** Send a queued action back to its agent with a comment — it never runs; the agent
 *  revises it in the same conversation and queues a corrected one. */
export async function requestAgentActionChanges(
  actionLaui: string,
  message: string,
): Promise<{ action_laui: string; status: string }> {
  return resolveAgentAction(actionLaui, 'reject', message);
}

export async function runAgentTask(
  agentTaskLaui: string,
  body: {
    prompt?: string;
    /** Resume this thread instead of starting a new one. */
    thread_laui?: string;
    source_wiki_laui?: string;
    source_wiki_lauis?: string[];
    /** Extra skills for this run only, layered on top of the agent's own and
     *  never written back to it. Order matters server-side: these go last, so
     *  they win where they disagree with a base skill. */
    skill_lauis?: string[];
    /** At most one decision per request, each needs `thread_laui`.
     *  approval: resumes an awaiting_handover thread, one decision for every
     *  pending tool call in that pause. cost/limit: answer a halted thread. */
    approval_decision?: 'approve' | 'reject';
    cost_decision?: 'approve' | 'reject';
    limit_decision?: 'approve' | 'reject';
    message?: string;
    extra_turns?: number;
    extra_tool_calls?: number;
  },
): Promise<RunAgentTaskResponse> {
  return httpJson<RunAgentTaskResponse>(`${AM_URL}/agent_task/run`, {
    method: 'POST',
    body: { ...body, agent_task_laui: agentTaskLaui },
  });
}

export async function pushToThread(threadId: string, prompt: string): Promise<unknown> {
  return httpJson(`${AM_URL}/thread/push`, {
    method: 'POST',
    body: { thread_laui: threadId, prompt },
  });
}

/** Append a transcript turn to an existing thread. */
export async function appendThreadTurn(body: {
  thread_laui: string;
  role: 'user' | 'assistant' | 'system' | 'tool';
  content: string;
  session_id: string;
  cost_usd?: number;
  created_at?: number;
  turn_index?: number;
  meta?: TranscriptTurnMeta | null;
}): Promise<unknown> {
  return httpJson(`${AM_URL}/thread/turn`, { method: 'POST', body });
}

export async function cancelThread(threadId: string): Promise<unknown> {
  return httpJson(`${AM_URL}/thread/update`, {
    method: 'POST',
    body: { thread_laui: threadId, cancel_requested: true },
  });
}

/** Answer a limit_halted thread's raise-or-stop prompt. `continue` grants the
 *  thread extra turns/tool calls and resumes the SAME graph from its
 *  checkpoint, so a tool call the model already emitted still executes. */
export async function resolveLimit(
  agentTaskLaui: string,
  threadId: string,
  decision: 'continue' | 'stop',
  extra?: { extra_turns?: number; extra_tool_calls?: number },
): Promise<RunAgentTaskResponse> {
  return runAgentTask(agentTaskLaui, {
    thread_laui: threadId,
    limit_decision: decision === 'continue' ? 'approve' : 'reject',
    extra_turns: extra?.extra_turns ?? 0,
    extra_tool_calls: extra?.extra_tool_calls ?? 0,
  });
}

/** Answer a cost_halted thread's continue/stop prompt. `continue` waives the
 *  cost ceiling for this thread and resumes the run from its checkpoint. */
export async function resolveCostLimit(
  agentTaskLaui: string,
  threadId: string,
  decision: 'continue' | 'stop',
): Promise<RunAgentTaskResponse> {
  return runAgentTask(agentTaskLaui, {
    thread_laui: threadId,
    cost_decision: decision === 'continue' ? 'approve' : 'reject',
  });
}

export async function getThread(threadId: string, enhanced = true): Promise<ThreadView> {
  const q = enhanced ? '?enhanced=true' : '';
  return httpJson<ThreadView>(`${AM_URL}/thread/${threadId}${q}`, { method: 'GET' });
}

export interface WikiUpdateBody {
  status?: string;
  thread_laui?: string;
  assigned_agent_laui?: string;
  child_name?: string;
  child_summary?: string;
  child_content?: string;
  child_kind?: string;
  child_tag?: string;
  child_status?: string;
}

/** Scroll-feed writeback: stamp a doc_wiki card's status/thread and/or append a
 *  deliverable version. Returns {status, wiki_laui, version_laui, version}. */
export async function updateWiki(wikiLaui: string, body: WikiUpdateBody): Promise<unknown> {
  return httpJson(`${AM_URL}/wiki/update`, {
    method: 'POST',
    body: { ...body, wiki_laui: wikiLaui },
  });
}

export interface WikiSearchHit {
  text: string;
  key: string;
  chunk_index?: number;
  score: number;
}

export interface WikiSearchResult {
  wiki_laui?: string;
  collection?: string;
  query?: string;
  results: WikiSearchHit[];
  error?: string;
}

/** Semantic search over a doc_wiki's Qdrant collection (no agent involved). */
export async function searchWiki(
  wikiLaui: string,
  query: string,
  topK = 5,
): Promise<WikiSearchResult> {
  return httpJson<WikiSearchResult>(`${AM_URL}/wiki/search`, {
    method: 'POST',
    body: { wiki_laui: wikiLaui, query, top_k: topK },
  });
}

/** A change-request anchored to a span of a deliverable. */
export interface CR {
  laui: string;
  name?: string;
  anchor?: string;
  instruction?: string;
  status?: string;
  target_revision?: number;
  thread_laui?: string;
  assigned_agent_laui?: string;
  resolved_in_revision?: number;
  created_at?: string;
}

/** Queue a change-request (highlight + ask) on a card's deliverable. The CR sits
 *  `open` until the reviewer batches the open CRs back into the doc's own thread
 *  via "Act on requests". Returns {cr_laui}. */
export async function createCR(
  wikiLaui: string,
  body: { anchor: string; instruction: string; target_revision?: number; agent_laui?: string },
): Promise<{ cr_laui?: string }> {
  return httpJson(`${AM_URL}/wiki/cr`, {
    method: 'POST',
    body: { ...body, wiki_laui: wikiLaui },
  });
}

/** One gated step of a design-doc card (``doc_wiki.steps``). */
export interface WikiStep {
  id: string;
  title: string;
  /** approved = queued behind the running step of an "approve remaining" run */
  status: 'pending' | 'approved' | 'running' | 'done' | 'failed';
  agent_laui?: string;
  thread_laui?: string;
  result?: string;
  approved_by?: string;
  approved_at?: string;
  approved_revision?: number;
  finished_at?: string;
}

/** Approve a plan step (human-only, in order) — or, with `all`, it and every remaining
 *  step — and run it: in `thread_laui` (chat plan mode) or else a new agent thread. */
export async function approveWikiStep(
  wikiLaui: string,
  stepId: string,
  opts: { thread_laui?: string; all?: boolean } = {},
): Promise<{ steps: WikiStep[]; thread_laui: string }> {
  return httpJson(`${AM_URL}/wiki/${wikiLaui}/steps/${stepId}/approve`, { method: 'POST', body: opts });
}

/** Create (idempotent on source+source_ref) a request card in a team's Inbox. */
export async function createWikiRequest(body: {
  team_laui: string;
  source: string;
  source_ref: string;
  name: string;
  summary?: string;
}): Promise<{ status: string; wiki_laui?: string; created?: boolean }> {
  return httpJson(`${AM_URL}/wiki/request`, { method: 'POST', body });
}

/** Add a tag to a card → soft-links it into <team>/tags/<tag>. Returns {tags}. */
export async function addDocTag(
  wikiLaui: string,
  tag: string,
  teamLaui: string,
): Promise<{ tags?: string[] }> {
  return httpJson(`${AM_URL}/wiki/tag`, {
    method: 'POST',
    body: { wiki_laui: wikiLaui, tag, team_laui: teamLaui, action: 'add' },
  });
}

/** Remove a tag from a card → unlinks it from <team>/tags/<tag>. Returns {tags}. */
export async function removeDocTag(
  wikiLaui: string,
  tag: string,
  teamLaui: string,
): Promise<{ tags?: string[] }> {
  return httpJson(`${AM_URL}/wiki/tag`, {
    method: 'POST',
    body: { wiki_laui: wikiLaui, tag, team_laui: teamLaui, action: 'remove' },
  });
}

/** A field of a connector's friendly form (rendered from the operator's connection). */
export interface ConnectorField {
  key: string;
  label: string;
  type: string; // text | password | url | select | oauth | drive_picker | onedrive_picker
  required?: boolean;
  placeholder?: string;
  help?: string;
  help_url?: string;
  default?: string;
  options?: string[];
  provider?: string; // oauth fields only, e.g. "google"
  scopes?: string[]; // oauth fields only
  auth_field?: string; // drive_picker fields only: which oauth field key holds its token
  destination?: string; //
}
/** A connector = an operator whose connection template carries a `_connector` block. */
export interface Connector {
  operator_laui: string;
  item_type: string;
  display_name: string;
  target: string; // requests | knowledge
  default_cron: string;
  fields: ConnectorField[];
  individual: boolean
}

/** Connector operators + their forms (rendered from each operator's connection). */
export async function listConnectors(): Promise<{ connectors: Connector[] }> {
  return httpJson(`${AM_URL}/connectors`, { method: 'GET' });
}

/** A post-sync agent rule: cards whose text contains `subtext` are handed to `agent_laui`. */
export interface AgentRule {
  subtext: string;
  agent_laui: string;
}

/** Save a connection (creds in content) under <team>/Connections + create its scheduled
 *  sync task under <team>/Automations. Returns {connection_laui, task_laui}. */
export async function connectTool(
  operatorLaui: string,
  content: Record<string, unknown>,
  teamLaui: string,
  frequency?: string,
  name?: string,
  tags?: string[],
  agentRules?: AgentRule[],
  agentRuleMode?: string,
  individual?: boolean,
): Promise<{ connection_laui?: string; task_laui?: string; task_error?: string; session_id?: string }> {
  return httpJson(`${AM_URL}/connectors/connect`, {
    method: 'POST',
    body: {
      operator_laui: operatorLaui, content, team_laui: teamLaui, name, frequency, tags,
      agent_rules: agentRules, agent_rule_mode: agentRuleMode,
      individual,
    },
  });
}

/** "Sync now" — run the connection's existing sync task ad-hoc. */
export async function runConnector(
  connectionLaui: string,
): Promise<{ task_laui?: string; session_id?: string }> {
  return httpJson(`${AM_URL}/connectors/run`, { method: 'POST', body: { connection_laui: connectionLaui } });
}

/** The connection's sync-task state + last run output (the "Sync now" feedback). */
export async function getConnectorStatus(
  connectionLaui: string,
): Promise<{ task_laui?: string; state?: string; last_run_output?: unknown; last_run_date?: string }> {
  return httpJson(`${AM_URL}/connectors/status?connection_laui=${encodeURIComponent(connectionLaui)}`, { method: 'GET' });
}

/** Tokens the Connect dialog stores (as a JSON blob) under an OAuth field. */
export interface GoogleTokens {
  access_token?: string;
  refresh_token?: string;
  token_expiry?: string;
  email?: string;
}

/** Build the Google consent URL for the given scopes (client id/secret live on the backend). */
export async function startGoogleOAuth(
  scopes: string[],
  state: string,
): Promise<{ auth_url: string; state: string }> {
  const q = new URLSearchParams({ scopes: scopes.join(' '), state }).toString();
  return httpJson(`${AM_URL}/connectors/oauth/google/start?${q}`, { method: 'GET' });
}

/** Exchange the auth code for tokens (client secret added server-side). */
export async function exchangeGoogleCode(
  code: string,
  redirectUri?: string,
): Promise<GoogleTokens & { session_id?: string }> {
  return httpJson(`${AM_URL}/connectors/oauth/google/callback`, {
    method: 'POST',
    body: { code, redirect_uri: redirectUri },
  });
}

/** The API key needed to boot the Google Picker widget (drive_picker fields). */
export async function getGooglePickerConfig(): Promise<{ api_key: string }> {
  return httpJson(`${AM_URL}/connectors/oauth/google/picker-config`, { method: 'GET' });
}

// ── where a generated document gets saved ───────────────────────────────────

export interface StorageDestination {
  provider: 'gdrive' | 'onedrive';
  connection_laui: string;
  name?: string;
  default_folder_id: string;
}

export async function listStorageDestinations(
  teamLaui: string,
  purpose: 'input' | 'output' = 'output',
): Promise<StorageDestination[]> {
  const res = await httpJson<{ destinations: StorageDestination[] }>(
    `${AM_URL}/storage/destinations?team_laui=${encodeURIComponent(teamLaui)}&purpose=${purpose}`,
    { method: 'GET' },
  );
  return res?.destinations ?? [];
}

/** A short-lived access token for opening the provider's own folder picker.
 *  Drive is connected with the `drive.file` scope (the app only sees files it
 *  created), so the picker is the only way to be granted a folder the user
 *  already had; a server-side folder listing would be empty. */
export async function mintStoragePickerToken(
  teamLaui: string,
  provider: 'gdrive' | 'onedrive',
  opts: { purpose?: 'input' | 'output'; resource?: string; personal?: boolean } = {},
): Promise<string> {
  const res = await httpJson<{ access_token: string }>(`${AM_URL}/storage/picker-token`, {
    method: 'POST',
    body: {
      team_laui: teamLaui,
      provider,
      purpose: opts.purpose ?? 'output',
      resource: opts.resource,
      personal: opts.personal ?? false,
    },
  });
  return res.access_token;
}

/** Tokens the Connect dialog stores (as a JSON blob) under an OAuth field —
 *  same shape as GoogleTokens, kept separate so callers don't conflate providers. */
export interface MicrosoftTokens {
  access_token?: string;
  refresh_token?: string;
  token_expiry?: string;
  email?: string;
}

/** Build the Microsoft consent URL for the given scopes (client id/secret live on the backend). */
export async function startMicrosoftOAuth(
  scopes: string[],
  state: string,
): Promise<{ auth_url: string; state: string }> {
  const q = new URLSearchParams({ scopes: scopes.join(' '), state }).toString();
  return httpJson(`${AM_URL}/connectors/oauth/microsoft/start?${q}`, { method: 'GET' });
}

/** Exchange the auth code for tokens (client secret added server-side). */
export async function exchangeMicrosoftCode(
  code: string,
  redirectUri?: string,
): Promise<MicrosoftTokens & { session_id?: string }> {
  return httpJson(`${AM_URL}/connectors/oauth/microsoft/callback`, {
    method: 'POST',
    body: { code, redirect_uri: redirectUri },
  });
}

/** Mint an access token from a stored refresh token, for Microsoft Graph (default) or a
 *  specific SharePoint/OneDrive site origin (what the File Picker v8 iframe needs for
 *  work/school accounts). Pass `personal: true` for consumer Microsoft accounts, whose
 *  picker page needs a differently-scoped token against the `consumers` authority instead —
 *  `resource` is ignored in that case. */
export async function mintMicrosoftAccessToken(
  refreshToken: string,
  resource?: string,
  personal?: boolean,
): Promise<{ access_token?: string; token_expiry?: string }> {
  return httpJson(`${AM_URL}/connectors/oauth/microsoft/token`, {
    method: 'POST',
    body: { refresh_token: refreshToken, resource, personal },
  });
}

export type IngestMode = 'full' | 'metadata';

export interface IngestBody {
  name: string;
  documents: { key: string; text: string }[];
  connection_laui?: string;
  collection_name?: string;
  team_laui?: string;
  mode?: IngestMode;
}

export interface IngestResult {
  wiki_laui?: string;
  mode?: IngestMode;
  collection_name?: string;
  doc_count?: number;
  chunk_count?: number;
  vector_dim?: number;
  error?: string;
}

/** Taskless VectorSync: embed uploaded documents into Qdrant + create a
 *  knowledge doc_wiki for them. */
export async function ingestWiki(body: IngestBody): Promise<IngestResult> {
  return httpJson<IngestResult>(`${AM_URL}/wiki/ingest`, { method: 'POST', body });
}

export interface IngestFilesBody {
  name: string;
  files: File[];
  pasted?: string;
  connection_laui?: string;
  team_laui?: string;
  mode?: IngestMode;
  tags?: string[];
  /** Vectorise onto an EXISTING doc_wiki instead of creating a new one — for a
   *  file already uploaded as a catalog row (see `uploadReferenceFile`). */
  target_laui?: string;
}

/** Upload raw .docx/.pdf/.md/.txt files — the server extracts their text then
 *  ingests (full = vectorize into Knowledge, metadata = description-only card). */
export async function ingestWikiFiles(body: IngestFilesBody): Promise<IngestResult> {
  const fd = new FormData();
  fd.append('name', body.name);
  fd.append('mode', body.mode ?? 'full');
  if (body.pasted) fd.append('pasted', body.pasted);
  if (body.connection_laui) fd.append('connection_laui', body.connection_laui);
  if (body.team_laui) fd.append('team_laui', body.team_laui);
  if (body.tags?.length) fd.append('tags', body.tags.join(','));
  if (body.target_laui) fd.append('target_laui', body.target_laui);
  for (const f of body.files) fd.append('files', f, f.name);

  const res = await fetch(`${AM_URL}/wiki/ingest_files`, {
    method: 'POST',
    body: fd,
    credentials: 'include',
  });
  const data = (await res.json().catch(() => null)) as IngestResult | { detail?: string } | null;
  if (!res.ok) {
    const msg =
      (data && 'detail' in data && typeof data.detail === 'string' && data.detail) ||
      `Upload failed (${res.status})`;
    return { error: msg };
  }
  return (data as IngestResult) ?? {};
}

/** Render agent-drafted Markdown to a DOCX/PDF and trigger a browser download. */
export async function downloadDoc(
  markdown: string,
  filename: string,
  format: 'docx' | 'pdf',
  title?: string,
): Promise<void> {
  const res = await fetch(`${AM_URL}/export/doc`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ markdown, filename, format, title }),
  });
  if (!res.ok) {
    let msg = `Export failed (${res.status})`;
    try {
      const j = await res.json();
      if (j?.detail) msg = typeof j.detail === 'string' ? j.detail : msg;
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${filename}.${format}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** A conversation tagged to a doc_wiki card (Chat sub-tabs). */
export interface WikiThread {
  laui: string;
  agent_task_laui: string;
  state: ThreadState;
  title?: string;
  updated_at?: string;
}

/** All conversations on a doc_wiki card, across agents (newest first). */
export async function listWikiThreads(wikiLaui: string): Promise<{ threads: WikiThread[] }> {
  const q = new URLSearchParams({ wiki_laui: wikiLaui });
  return httpJson<{ threads: WikiThread[] }>(`${AM_URL}/threads?${q.toString()}`, { method: 'GET' });
}

export interface ThreadSummary {
  laui: string;
  state: ThreadState;
  title?: string;
  created_at?: string;
  updated_at?: string;
}

export async function listThreads(agentTaskLaui: string): Promise<ThreadSummary[]> {
  const q = new URLSearchParams({ agent_task_laui: agentTaskLaui });
  const r = await httpJson<{ threads: ThreadSummary[] }>(
    `${AM_URL}/threads?${q.toString()}`,
    { method: 'GET' },
  );
  return r.threads ?? [];
}

export async function renameThread(threadId: string, title: string): Promise<unknown> {
  return httpJson(`${AM_URL}/thread/update`, {
    method: 'POST',
    body: { thread_laui: threadId, title },
  });
}

export interface SkillRefinement {
  refinement_id: string;
  target_skill_laui: string;
  proposed_content: string;
  current_content?: string;
  diff_summary: string;
  rationale: string;
  state: 'pending' | 'approved' | 'merged' | 'rejected';
  created_at?: number;
}

export async function listRefinements(skillLaui: string): Promise<SkillRefinement[]> {
  const r = await httpJson<{ refinements: SkillRefinement[] }>(
    `${AM_URL}/skill_refinement/${skillLaui}`,
    { method: 'GET' },
  );
  return r.refinements ?? [];
}

/** Update a proposed skill refinement through the unified update endpoint. */
export async function updateSkillRefinement(
  refinementId: string,
  state: 'approved' | 'rejected',
): Promise<unknown> {
  return httpJson(`${AM_URL}/skill_refinement/update`, {
    method: 'POST',
    body: { skill_refinement_laui: refinementId, state },
  });
}

export async function approveRefinement(refinementId: string): Promise<unknown> {
  return updateSkillRefinement(refinementId, 'approved');
}

export async function rejectRefinement(refinementId: string): Promise<unknown> {
  return updateSkillRefinement(refinementId, 'rejected');
}

export async function deleteThread(threadId: string): Promise<unknown> {
  return httpJson(`${AM_URL}/thread/${threadId}`, { method: 'DELETE' });
}

// ── Agent tool/subagent configuration (tool-permissions editor) ────────────

/** A tool available to attach to an agent, from either the user's MCP
 *  toolset (source: 'mcp') or AM's own built-in registry (source: 'builtin',
 *  e.g. calculator/web_search). */
export interface AvailableTool {
  name: string;
  description?: string;
  input_schema?: Record<string, unknown>;
  source: 'mcp' | 'builtin';
}

export async function listAvailableTools(): Promise<AvailableTool[]> {
  const r = await httpJson<{ tools: AvailableTool[] }>(`${AM_URL}/mcp/tools`, { method: 'GET' });
  return r.tools ?? [];
}

/** One entry in an agent's tool_allowlist: a tool it may call, with an
 *  optional hard approval gate and simple per-parameter constraints. */
export interface ToolGrant {
  name: string;
  requires_approval: boolean;
  param_constraints?: Record<string, Record<string, unknown>> | null;
  interrupt_when?: Record<string, unknown> | null;
}

/** A chat group an agent may post to without approval. */
export interface AutoApprovePost {
  action_laui: string;
  connection_laui: string;
  /** The channel's id, not its name. */
  channel: string;
  label?: string;
}

/** A subagent this agent may delegate to, with optional per-parent overrides
 *  of its default skills/tools. */
export interface SubAgentRef {
  laui: string;
  overrides?: {
    skill_lauis?: string[];
    tool_allowlist?: ToolGrant[];
    /** Per-parent tool-call budget for this delegate (wins over the subagent's own). */
    max_tool_calls?: number;
  } | null;
}

export interface AgentTaskConfig {
  laui: string;
  name: string;
  description?: string;
  connection_laui?: string;
  skill_laui?: string;
  skill_lauis?: string[];
  engine?: 'legacy' | 'deep';
  /** How external actions run: 'automatic' executes immediately; 'manual_confirmation'
   *  queues each as a pending_approval agent_action for the user to approve first. */
  automation_mode?: 'automatic' | 'manual_confirmation';
  /** With 'manual_confirmation': the groups it may still post to without approval. */
  auto_approve_posts?: AutoApprovePost[] | null;
  /** Which custom viewer this agent opens its work in. An extension point with
   *  no viewers registered today; unset means the generic chat surface. */
  viewer?: string;
  subagents?: SubAgentRef[];
  tool_allowlist?: ToolGrant[] | null;
  max_turns?: number;
  /** Tool-call budget per run for the lead agent; it finishes gracefully when exhausted. */
  max_tool_calls?: number;
  /** Per-tool-call wall timeout (seconds) for this agent and its subagents. */
  tool_timeout_seconds?: number;
  cost_ceiling_thread_usd?: number;
  // the agent's own location, so the UI can create a new `subagent` item in the
  // same team via the generic catalog API
  parent_laui?: string;
  project_laui?: string;
  account_laui?: string;
}

export async function getAgentTaskConfig(agentTaskLaui: string): Promise<AgentTaskConfig> {
  return await getCatalogItemById(agentTaskLaui) as AgentTaskConfig
}

export async function updateAgentTaskConfig(
  agentTaskLaui: string,
  body: Partial<
    Pick<
      AgentTaskConfig,
      | 'name'
      | 'description'
      | 'connection_laui'
      | 'skill_laui'
      | 'skill_lauis'
      | 'engine'
      | 'automation_mode'
      | 'auto_approve_posts'
      | 'subagents'
      | 'tool_allowlist'
      | 'max_turns'
      | 'max_tool_calls'
      | 'tool_timeout_seconds'
      | 'cost_ceiling_thread_usd'
    >
  >,
): Promise<{ agent_task_laui: string; updated: string[] }> {
  const agentTask = await getCatalogItemById(agentTaskLaui)
  await createCatalogItem({...agentTask, ...body})
  return {agent_task_laui: agentTaskLaui, updated: Object.keys(body)}
}

/** Agent_task items available to pick as a subagent (searches by item_type). */
export async function listAgentTasks(): Promise<{ laui: string; name: string }[]> {
  const res = await searchCatalogItems('agent_task', false, { perPage: 200, projection: ['name'] })
  const rows = (res?.items ?? []) as { item?: { laui?: string; name?: string }; laui?: string; name?: string }[];
  return rows
    .map((r) => r?.item ?? r)
    .filter((it): it is { laui: string; name: string } => !!it?.laui && !!it?.name)
    .map((it) => ({ laui: it.laui, name: it.name }));
}

/** First-class `subagent` catalog items available to attach to any agent. Uses
 *  the generic catalog search — a subagent is an ordinary catalog item type. */
export async function listSubagents(): Promise<{ laui: string; name: string }[]> {
  const res = await searchCatalogItems('subagent', false, { perPage: 200, projection: ['name'] });
  // /catalog/search returns rows either flat ({laui, name}) or wrapped
  // ({item: {...}}) depending on the endpoint — read both, same as the
  // backend's own helper (`it.get("item", it)` in src/am/catalog.py).
  // Assuming only the wrapped shape silently emptied the delegate picker.
  const rows = (res?.items ?? []) as { item?: { laui?: string; name?: string }; laui?: string; name?: string }[];
  return rows
    .map((r) => r?.item ?? r)
    .filter((it): it is { laui: string; name: string } => !!it?.laui && !!it?.name)
    .map((it) => ({ laui: it.laui, name: it.name }));
}

export interface CreateSubagentBody {
  name: string;
  description?: string;
  content?: string; // the subagent's instructions / system prompt
  tool_allowlist?: ToolGrant[] | null;
  connection_laui?: string | null;
  /** Tool-call budget per delegation (graceful finish when exhausted). */
  max_tool_calls?: number;
  parent_laui: string; // team folder to create it under
  project_laui?: string;
  account_laui?: string;
}

/** Create a new `subagent` catalog item via the generic catalog API. Returns
 *  its laui + name so the caller can attach it to an agent's `subagents`. */
export async function createSubagent(body: CreateSubagentBody): Promise<{ laui: string; name: string }> {
  const res = await createCatalogItem({
    item_type: 'subagent',
    name: body.name,
    description: body.description ?? '',
    content: body.content ?? '',
    tool_allowlist: body.tool_allowlist ?? null,
    connection_laui: body.connection_laui ?? undefined,
    max_tool_calls: body.max_tool_calls ?? undefined,
    parent_laui: body.parent_laui,
    project_laui: body.project_laui,
    account_laui: body.account_laui,
  });
  return { laui: res?.item_laui ?? res?.laui, name: body.name };
}

// ── Doc templates + generated Word attachments (the reply doc-editor flow) ────

/** A firm-letterhead .docx template stored for the reply doc generator. */
export interface DocTemplate {
  laui: string;
  name: string;
}

export async function listDocTemplates(): Promise<DocTemplate[]> {
  const r = await httpJson<{ templates: DocTemplate[] }>(`${AM_URL}/doc_templates`, {
    method: 'GET',
  });
  return r.templates ?? [];
}

/** Upload a .docx letterhead template (multipart — httpJson is JSON-only, so raw fetch). */
export async function uploadDocTemplate(
  file: File,
  name: string,
  projectLaui: string,
  accountLaui: string,
): Promise<DocTemplate> {
  const form = new FormData();
  form.append('file', file);
  form.append('name', name);
  form.append('project_laui', projectLaui);
  form.append('account_laui', accountLaui);
  const res = await fetch(`${AM_URL}/doc_template`, {
    method: 'POST',
    body: form,
    credentials: 'include',
  });
  if (!res.ok) {
    let detail = `Upload failed (${res.status})`;
    try {
      const j = await res.json();
      detail = j?.detail?.message || j?.detail || j?.message || detail;
    } catch {
      /* keep default */
    }
    throw new Error(detail);
  }
  return (await res.json()) as DocTemplate;
}

export async function deleteDocTemplate(laui: string): Promise<unknown> {
  return httpJson(`${AM_URL}/doc_template/${laui}`, { method: 'DELETE' });
}

/** Upload a reference document for a team, create the
 *  doc_wiki(kind=template_source) row an agent can find and mark up, and
 *  vectorise it so the agent can also SEARCH it. Returns the new item's laui.
 *  Generic — used by any agent surface's attachments.
 *
 *  Where the bytes land depends on what the team has connected, and the server
 *  decides (`POST /storage/upload`): with a Drive/OneDrive connected they go
 *  there and the row carries a `storage_ref`; with nothing connected they come
 *  back base64 and are stored on the row itself (Mongo). Either way the same three things happen —
 *  the file is kept, the row exists in Mongo, the text goes into Qdrant — so an
 *  upload is never refused for want of a connector.
 *
 *  Uploading without the third is what made an attached source of truth
 *  unreadable — `search_wiki` over a row with no `collection_name` answers
 *  "wiki is missing collection_name or connection", and an agent handed a file
 *  it cannot open starts guessing at file paths. */
export async function uploadReferenceFile(
  file: File,
  teamLaui: string,
  parentLaui?: string,
  /** Called when the upload succeeded but with a caveat worth showing: the file
   *  could not be indexed for search, or (no storage connected) it was kept on
   *  the item itself and reduced to its text because it was too large to keep
   *  whole. Not an error — the document is usable — but silence would move the
   *  confusion downstream. */
  onWarning?: (reason: string) => void,
  /** What the row IS. Defaults to an uploaded source document; pass
   *  'knowledge' for text that is only ever read and searched. */
  kind: string = 'template_source',
  /** Extra fields to stamp on the row — e.g. `created_by_thread_laui`, which is
   *  what lets a surface show "the documents this conversation produced". */
  extra?: Record<string, unknown>,
): Promise<string> {
  const form = new FormData();
  form.append('file', file);
  form.append('team_laui', teamLaui);
  form.append('purpose', 'input');
  const res = await fetch(`${AM_URL}/storage/upload`, {
    method: 'POST',
    body: form,
    credentials: 'include',
  });
  if (!res.ok) {
    let detail = `Upload failed (${res.status})`;
    try {
      const j = await res.json();
      detail = j?.detail?.message || j?.detail || j?.message || detail;
    } catch {
      /* keep default */
    }
    throw new Error(detail);
  }
  const {
    storage_ref,
    size_bytes,
    body,
    content_type,
    note,
  } = (await res.json()) as {
    storage_ref: Record<string, unknown> | null;
    size_bytes: number;
    /** base64 of the file (or of its extracted text) when nothing is connected. */
    body?: string;
    /** What `body` actually holds — persist it, it drives how the text is read. */
    content_type?: string;
    note?: string | null;
  };
  if (note) onWarning?.(note);
  // doc_wiki requires project_laui/account_laui on create (not inferred from
  // parent_laui server-side) — pull them off the team, same as every other
  // catalog-item creator in this file (e.g. createSubagent).
  const team = await getCatalogItemById(teamLaui);
  const created = await createCatalogItem({
    item_type: 'doc_wiki',
    name: file.name,
    parent_laui: parentLaui || teamLaui,
    project_laui: team?.project_laui,
    account_laui: team?.account_laui,
    kind,
    team_laui: teamLaui,
    // Exactly one of these carries the file — see the note above.
    ...(storage_ref ? { storage_ref } : { body }),
    content_type: content_type || file.type || 'application/octet-stream',
    size_bytes,
    ...extra,
  });
  const laui = created?.item_laui;
  if (!laui) throw new Error('Could not create the document.');

  // Vectorise ONTO the row just created (`target_laui`) rather than letting
  // ingest mint a second one — two coupled rows per file is worse than none.
  // Best-effort: a workspace with no vector store still gets a perfectly usable
  // document to mark up, so this must never fail the upload.
  try {
    const res = await ingestWikiFiles({
      name: file.name,
      files: [file],
      team_laui: teamLaui,
      mode: 'full',
      target_laui: String(laui),
    });
    if (res.error) onWarning?.(res.error);
    else if (!res.chunk_count) onWarning?.(NO_VECTOR_STORE);
  } catch {
    onWarning?.(NO_VECTOR_STORE);
  }
  return String(laui);
}

/** Is this failure "no Drive/OneDrive connected for this team"?
 *
 *  The backend answers that with one actionable 400 (`storage/resolve.py`'s
 *  `not_connected`), and matching ITS wording rather than any mention of
 *  Settings → Connectors matters: several other messages name that screen as the
 *  fix without meaning "nothing could be stored" (a file too large to keep
 *  inline, for one), and those are per-file problems, not a blocked surface.
 *
 *  A genuinely blocked surface deserves a persistent, actionable panel rather
 *  than a snackbar that vanishes — nothing the user does in this view will fix
 *  it, so a message they can miss is a message that strands them. Uploads no
 *  longer raise it (they fall back to storing the file on the item itself); the
 *  paths that must write to the team's own storage — saving a generated
 *  document to a destination — still do. */
export function isStorageNotConnected(e: unknown): boolean {
  const msg = e instanceof Error ? e.message : typeof e === 'string' ? e : '';
  return /Connect a (\w+ )?(input|output|both) storage provider/i.test(msg);
}

export const NO_VECTOR_STORE =
  'Uploaded and saved, but it could not be indexed for search — this workspace ' +
  'has no vector store connected, so an agent can open the file but not search ' +
  'it. Connect one in Settings → Connectors.';

/** One document generated into a Word attachment on a reply. */
export interface DocAttachment {
  filename: string;
  /** HTML-subset content the action renders to .docx (also stored for download). */
  content: string;
  /** Optional letterhead template to start the document from. */
  template_laui?: string;
  title?: string;
}

/** Persist the documents a reply was sent with, so the email view can show a chip. */
export async function recordReplyAttachments(
  cardLaui: string,
  attachments: DocAttachment[],
): Promise<{ attachments: { laui: string; filename: string }[] }> {
  return httpJson(`${AM_URL}/gmail/attachments`, {
    method: 'POST',
    body: { card_laui: cardLaui, attachments },
  });
}

export async function listReplyAttachments(
  cardLaui: string,
): Promise<{ laui: string; filename: string }[]> {
  const r = await httpJson<{ attachments: { laui: string; filename: string }[] }>(
    `${AM_URL}/gmail/attachments/${cardLaui}`,
    { method: 'GET' },
  );
  return r.attachments ?? [];
}

/** Direct download URL for a generated attachment (rendered to .docx server-side). */
export function replyAttachmentDownloadUrl(attachmentLaui: string): string {
  return `${AM_URL}/gmail/attachment/${attachmentLaui}`;
}

export function createAgentTask(request: any): Promise<{ task_laui: string }> {
  return httpJson(`${AM_URL}/agent_task`, {
    method: 'POST',
    body: request,
  });
}
