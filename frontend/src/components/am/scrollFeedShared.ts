/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { ink, tint } from '@/styles/colors';

/** A doc_wiki "card" as it appears in the Scroll feed (projection_fields). */
export interface DocWikiCard {
  laui: string;
  name: string;
  description?: string;
  summary?: string;
  kind?: string; // knowledge | request | deliverable
  status?: string; // new | assigned | in_progress | needs_review | done
  tag?: string;
  tags?: string[]; // cross-cutting labels (faceted browse via <team>/tags/<tag>)
  source?: string; // email | gmail | calendar | slack | manual | agent | upload | github
  source_ref?: string;
  source_url?: string; // link back to the origin (e.g. the GitHub issue/PR)
  // structured email fields (source=gmail) — power the rich email detail view
  email_subject?: string;
  email_from?: string;
  email_to?: string;
  email_cc?: string;
  email_date?: string;
  body?: string; // rich (HTML) email body — fetched on the full item, not the projection
  collection_name?: string; // set on a vector-backed knowledge card (Qdrant)
  content_mode?: string; // full (vectorized) | metadata (description only)
  source_kind?: string; // unstructured | structured | authored
  doc_count?: number;
  chunk_count?: number;
  thread_laui?: string; // the executing agent thread (link back to the chat)
  assigned_agent_laui?: string; // the agent that thread belongs to
  latest_version_laui?: string;
  source_wiki_laui?: string;
  parent_laui?: string;
  created_at?: string | number;
  // client-enriched: how many doc_wiki children (generated deliverables) the card
  // has — the same number shown on the detail panel's "Docs (N)" tab.
  docCount?: number;
  assignee?: string;
}

// Pending = anything still needing action (incl. "your review"); Done = approved only.
export const OPEN_STATUSES = new Set(['new', 'assigned', 'in_progress', 'needs_review']);
export const DONE_STATUSES = new Set(['done']);

/** Accent for the Agent view: the theme accent (a hint of red in dark, indigo in light). */
export const SCROLL_BRAND = 'var(--accent)';

/** Colored category-tag chip (label + background), like the mockup badges. */
export function tagStyle(tag?: string): { bg: string; fg: string } {
  switch ((tag || '').toLowerCase()) {
    case 'client':
      return { bg: tint('#e0edff', '#2563eb'), fg: ink('#2563eb') };
    case 'meeting':
      return { bg: tint('#dcfce7', '#16a34a'), fg: ink('#16a34a') };
    case 'decision':
      return { bg: tint('#fef3c7', '#b45309'), fg: ink('#b45309') };
    case 'status':
      return { bg: tint('#e0f2fe', '#0369a1'), fg: ink('#0369a1') };
    case 'team':
      return { bg: tint('#ede9fe', '#7c3aed'), fg: ink('#7c3aed') };
    case 'cross-team':
      return { bg: tint('#fce7f3', '#db2777'), fg: ink('#db2777') };
    case 'legal':
      return { bg: tint('#fee2e2', '#dc2626'), fg: ink('#dc2626') };
    default:
      return { bg: tint('#f1f5f9', '#475569'), fg: ink('#475569') };
  }
}

/** Colored status chip background. */
export function statusColor(status?: string): string {
  switch (status) {
    case 'new':
      return '#6366f1';
    case 'assigned':
      return '#0ea5e9';
    case 'in_progress':
      return '#f59e0b';
    case 'needs_review':
      return '#8b5cf6';
    case 'done':
      return '#10b981';
    default:
      return '#94a3b8';
  }
}

/** Whose turn is it? — the GitHub-notifications axis for the left list. */
export function whoseTurn(status?: string): { icon: string; label: string } {
  switch (status) {
    case 'in_progress':
      return { icon: '🟠', label: 'agent working' };
    case 'needs_review':
      return { icon: '🔵', label: 'your review' };
    case 'done':
      return { icon: '✅', label: 'done' };
    case 'assigned':
      return { icon: '🔵', label: 'your turn' };
    default:
      return { icon: '🔵', label: 'new' };
  }
}

/** Is this card an email brought in by a connector? */
export function isEmailSource(source?: string): boolean {
  return source === 'gmail' || source === 'email';
}

/**
 * The Gmail connector prepends a machine-readable "Reply context — …" line to the
 * summary (so the agent/reply action can target the thread). Strip it for display.
 */
export function stripReplyContext(summary?: string): string {
  if (!summary) return '';
  const nl = summary.indexOf('\n\n');
  if (nl !== -1 && summary.trimStart().startsWith('Reply context —')) {
    return summary.slice(nl + 2).trimStart();
  }
  return summary;
}

/** A one-line preview of an email body (reply-context header removed, newlines flattened). */
export function emailSnippet(summary?: string): string {
  return stripReplyContext(summary).replace(/\s+/g, ' ').trim().slice(0, 120);
}

/** Fields the reply action needs, parsed from the "Reply context — …" header line. */
export interface ReplyContext {
  thread_laui?: string;
  message_id?: string;
  from?: string;
  subject?: string;
}

/**
 * Parse the machine-readable "Reply context — thread_laui: … | message_id: … | from: … |
 * subject: …" line the Gmail connector prepends to a card's summary. Returns the fields
 * a reply needs (thread id + sender + subject); empty object if the line is absent.
 */
export function parseReplyContext(summary?: string): ReplyContext {
  if (!summary) return {};
  const line = summary.split('\n')[0] || '';
  if (!line.trimStart().startsWith('Reply context')) return {};
  const grab = (key: string) => {
    const m = line.match(new RegExp(`${key}:\\s*([^|]*)`));
    return m ? m[1].trim() : undefined;
  };
  return {
    thread_laui: grab('thread_laui'),
    message_id: grab('message_id'),
    from: grab('from'),
    subject: grab('subject'),
  };
}

// ── Mailbox: item-kind, arrange / group / filter helpers (shared by the list) ──

/** The three leaf types the Mailbox reads: request cards, full knowledge, metadata-only. */
export type CardKind = 'request' | 'knowledge' | 'metadata';

/** A knowledge card that stores only a description (no vector collection). */
export function isMetadata(c: DocWikiCard): boolean {
  return c.content_mode === 'metadata' || (!c.collection_name && c.source_kind === 'structured');
}

/** Classify a card into the leaf type that drives its row template + reader. */
export function cardKind(c: DocWikiCard): CardKind {
  if ((c.kind ?? 'knowledge') === 'knowledge') return isMetadata(c) ? 'metadata' : 'knowledge';
  return 'request';
}

export type SortKey = 'date' | 'status' | 'source' | 'sender' | 'name';
export type SortDir = 'asc' | 'desc';
export type GroupKey = 'none' | 'status' | 'source' | 'label' | 'date' | 'sender';

/** Active list filters (all cheap — read straight off the card projection). */
export interface FilterState {
  unread?: boolean; // only OPEN_STATUSES
  statuses?: string[]; // new | assigned | in_progress | needs_review | done
  sources?: string[]; // email | gmail | jira | slack | github | agent | …
  kinds?: CardKind[];
  assignedToMe: boolean;
}

/** A named arrange+group+filter combo the user can save per team. */
export interface SavedView {
  name: string;
  sort: SortKey;
  dir: SortDir;
  group: GroupKey;
  filter: FilterState;
}

/** Lower rank sorts first: things needing you, then in-flight, then done. */
export function statusRank(status?: string): number {
  switch (status) {
    case 'needs_review':
      return 0;
    case 'assigned':
      return 1;
    case 'new':
      return 2;
    case 'in_progress':
      return 3;
    case 'done':
      return 4;
    default:
      return 5;
  }
}

function epoch(ts?: string | number): number {
  if (!ts) return 0;
  const d = new Date(typeof ts === 'number' ? ts * 1000 : ts).getTime();
  return isNaN(d) ? 0 : d;
}

/** The sender/origin shown on a row and used for the "Sender" sort/group. */
export function cardSender(c: DocWikiCard): string {
  return (isEmailSource(c.source) ? c.email_from || c.source_ref : c.source_ref) || '';
}

/** Today / Earlier this week / Earlier — the Outlook date-bucket group headers. */
export function dateBucket(ts?: string | number): { label: string; rank: number } {
  const t = epoch(ts);
  if (!t) return { label: 'No date', rank: 3 };
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startOfWeek = startOfToday - ((now.getDay() + 6) % 7) * 86400000; // Monday
  if (t >= startOfToday) return { label: 'Today', rank: 0 };
  if (t >= startOfWeek) return { label: 'Earlier this week', rank: 1 };
  return { label: 'Earlier', rank: 2 };
}

/** Comparator for the active sort key + direction (stable-ish; ties break on date desc). */
export function cardComparator(
  sort: SortKey,
  dir: SortDir,
): (a: DocWikiCard, b: DocWikiCard) => number {
  const sign = dir === 'asc' ? 1 : -1;
  return (a, b) => {
    let d = 0;
    switch (sort) {
      case 'date':
        d = epoch(a.created_at) - epoch(b.created_at);
        break;
      case 'status':
        d = statusRank(a.status) - statusRank(b.status);
        break;
      case 'source':
        d = (a.source || '').localeCompare(b.source || '');
        break;
      case 'sender':
        d = cardSender(a).localeCompare(cardSender(b));
        break;
      case 'name':
        d = (a.name || '').localeCompare(b.name || '');
        break;
    }
    if (d !== 0) return sign * d;
    return epoch(b.created_at) - epoch(a.created_at); // newest first on ties
  };
}

/** The group a card falls into for the chosen group-by (label + a stable sort rank). */
export function groupOf(
  c: DocWikiCard,
  group: GroupKey,
): { key: string; label: string; rank: number } {
  switch (group) {
    case 'status': {
      const s = c.status || 'new';
      return { key: s, label: whoseTurn(s).label, rank: statusRank(s) };
    }
    case 'source': {
      const s = c.source || 'manual';
      return { key: s, label: s, rank: 0 };
    }
    case 'label': {
      const t = (c.tags ?? [])[0] || '—';
      return { key: t, label: t, rank: 0 };
    }
    case 'date': {
      const b = dateBucket(c.created_at);
      return { key: b.label, label: b.label, rank: b.rank };
    }
    case 'sender': {
      const s = cardSender(c) || '—';
      return { key: s, label: s, rank: 0 };
    }
    default:
      return { key: 'all', label: '', rank: 0 };
  }
}

/** True if the card passes every active filter (empty filter ⇒ everything passes). */
export function matchesFilter(c: DocWikiCard, f: FilterState, userEmail: string): boolean {
  if (f.unread && !OPEN_STATUSES.has(c.status ?? 'new')) return false;
  if (f.statuses?.length && !f.statuses.includes(c.status ?? 'new')) return false;
  if (f.sources?.length && !f.sources.includes(c.source ?? 'manual')) return false;
  if (f.kinds?.length && !f.kinds.includes(cardKind(c))) return false;
  if (f.assignedToMe && c.assignee !== userEmail) return false;
  return true;
}

/** The blob a free-text search matches against (name + summary + sender + tags). */
export function cardSearchText(c: DocWikiCard): string {
  return `${c.name ?? ''} ${c.summary ?? ''} ${cardSender(c)} ${c.tag ?? ''} ${(c.tags ?? []).join(' ')}`.toLowerCase();
}

/** Compact "x ago" from an ISO string or epoch-seconds number. */
export function timeAgo(ts?: string | number): string {
  if (!ts) return '';

  let d: Date;
  if (typeof ts === 'number') {
    // Check if timestamp is in seconds vs milliseconds
    d = new Date(ts < 1e11 ? ts * 1000 : ts);
  } else {
    // If ISO string lacks 'Z' or offset (+/-), append 'Z' to force UTC parsing
    const normalizedTs =
      typeof ts === 'string' && !ts.endsWith('Z') && !/[+-]\d{2}:\d{2}$/.test(ts) ? `${ts}Z` : ts;
    d = new Date(normalizedTs);
  }

  const ms = Date.now() - d.getTime();
  if (isNaN(ms)) return '';

  // Handle minor future clock skew
  if (ms < 0) return 'just now';

  const m = Math.floor(ms / 60000);
  if (m < 1) return 'just now';
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  const days = Math.floor(h / 24);
  return `${days}d ago`;
}
