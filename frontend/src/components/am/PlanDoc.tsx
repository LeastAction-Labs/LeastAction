/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import {
  type ReactNode,
  isValidElement,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';

import CloseIcon from '@mui/icons-material/Close';
import FastForwardIcon from '@mui/icons-material/FastForward';
import LaunchIcon from '@mui/icons-material/Launch';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import RateReviewOutlinedIcon from '@mui/icons-material/RateReviewOutlined';
import ReplayIcon from '@mui/icons-material/Replay';
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  IconButton,
  TextField,
  Typography,
} from '@mui/material';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

import MarkdownRenderer, { MarkdownPre } from '@/components/browse/MarkdownRenderer';
import type { CR, TranscriptTurn, WikiStep } from '@/services/am.service';
import { getCatalogItemById, getChildCatalogNodesByType } from '@/services/catalog.service';

import { ToolCallRow } from './SubagentDetail';

/**
 * Plan mode — a plan document with gated steps. The drafting agent writes the plan
 * as markdown (each executable step a `## heading`) and declares the steps on its
 * doc_wiki card (`update_wiki(steps=…)`). Each step gets a StepBar — Approve & run /
 * Approve remaining / Reject with feedback, then its live status and result — under
 * its heading in the document (PlanDoc), in the chat's steps rail (PlanStepsRail),
 * and the run of an approved step gets its own chat tab (StepRunView).
 */

// Steps match their heading as rendered — mirror of the backend's manage._norm
// (drop inline emphasis, collapse whitespace, lowercase).
export const normTitle = (t?: string) =>
  (t ?? '').replace(/[*_`]/g, '').split(/\s+/).filter(Boolean).join(' ').toLowerCase();

const textOf = (n: ReactNode): string =>
  typeof n === 'string' || typeof n === 'number'
    ? String(n)
    : Array.isArray(n)
      ? n.map(textOf).join('')
      : isValidElement(n)
        ? textOf((n.props as { children?: ReactNode }).children)
        : '';

export const STEP_CHIP: Record<WikiStep['status'], { label: string; color: string }> = {
  pending: { label: 'Awaiting approval', color: '#8b5cf6' },
  approved: { label: 'Approved · queued', color: '#0ea5e9' },
  running: { label: 'Running…', color: '#f59e0b' },
  done: { label: '✓ Done', color: '#16a34a' },
  failed: { label: 'Failed', color: '#dc2626' },
};

/** The prompt that sends reviewer change-requests back to the drafting agent. */
export function revisePrompt(
  wikiLaui: string,
  crs: Pick<CR, 'laui' | 'anchor' | 'instruction'>[],
  hasSteps: boolean,
) {
  const lines = crs
    .map(
      (c, i) =>
        `${i + 1}. On "${(c.anchor || '').slice(0, 100)}": ${c.instruction} [cr_laui=${c.laui}]`,
    )
    .join('\n');
  return (
    `The reviewer left ${crs.length} change request(s) on this document (doc_wiki ${wikiLaui}):\n` +
    `${lines}\n\n` +
    `Revise the latest version to address ALL of them (keep everything else intact), then call ` +
    `update_wiki(wiki_laui="${wikiLaui}", status="needs_review", cr_lauis=${JSON.stringify(crs.map((c) => c.laui))}, ` +
    `child_content=<the full revised document>, child_summary=<one line>` +
    (hasSteps ? `, steps=<the same ordered step titles>` : '') +
    `).`
  );
}

const ago = (iso?: string) => {
  if (!iso) return '';
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  return m < 1
    ? 'just now'
    : m < 60
      ? `${m}m ago`
      : m < 1440
        ? `${Math.round(m / 60)}h ago`
        : `${Math.round(m / 1440)}d ago`;
};

/** What every step surface needs: the step list and what the reviewer can do with it. */
export interface StepActions {
  steps: WikiStep[];
  /** Approve/Reject offered (latest version, agent not mid-run). */
  canAct: boolean;
  /** normTitle()s of steps with an open change request (revision pending). */
  revising: Set<string>;
  onApprove: (s: WikiStep, all: boolean) => Promise<void>;
  onReject: (s: WikiStep, feedback: string) => Promise<void>;
  onViewRun?: (s: WikiStep) => void;
  agentName?: (laui?: string) => string;
}

/** One step's status + actions. `withTitle` for lists (the rail), where no heading sits above it. */
export function StepBar({
  step: s,
  steps,
  canAct,
  revising,
  onApprove,
  onReject,
  onViewRun,
  agentName,
  withTitle,
}: StepActions & { step: WikiStep; withTitle?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [text, setText] = useState('');

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch {
      /* httpJson already toasted the reason */
    } finally {
      setBusy(false);
    }
  };
  const reject = () =>
    void run(async () => {
      await onReject(s, text.trim());
      setRejecting(false);
      setText('');
    });

  const idx = steps.findIndex((x) => x.id === s.id);
  const blocker = steps.slice(0, idx).find((p) => p.status !== 'done');
  const inFlight = steps.some((p) => p.status === 'running' || p.status === 'approved');
  const isRevising = revising.has(normTitle(s.title));
  const actionable =
    canAct &&
    !inFlight &&
    !blocker &&
    !isRevising &&
    (s.status === 'pending' || s.status === 'failed');
  const remaining = steps.slice(idx).filter((p) => p.status !== 'done').length;
  const chip = STEP_CHIP[s.status] ?? STEP_CHIP.pending;

  return (
    <Box
      sx={{
        my: 1,
        p: 1.25,
        borderRadius: 1.5,
        border: `1px solid ${chip.color}40`,
        bgcolor: `${chip.color}0d`,
      }}
    >
      {withTitle && (
        <Typography
          sx={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-primary)', mb: 0.5 }}
        >
          {s.title}
        </Typography>
      )}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
        <Typography sx={{ fontSize: '0.68rem', fontWeight: 700, color: 'var(--text-secondary)' }}>
          STEP {idx + 1} of {steps.length}
        </Typography>
        <Chip
          label={chip.label}
          size="small"
          icon={
            s.status === 'running' ? (
              <CircularProgress size={10} sx={{ color: '#fff !important' }} />
            ) : undefined
          }
          sx={{ height: 18, fontSize: '0.6rem', bgcolor: chip.color, color: '#fff' }}
        />
        {s.status === 'pending' && blocker && (
          <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)' }}>
            🔒 waiting on “{blocker.title}”
          </Typography>
        )}
        {isRevising && (
          <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)' }}>
            ✎ revision requested
          </Typography>
        )}
        <Box sx={{ flex: 1 }} />
        {s.thread_laui && onViewRun && s.status !== 'pending' && (
          <Button
            size="small"
            startIcon={<LaunchIcon sx={{ fontSize: 14 }} />}
            onClick={() => onViewRun(s)}
            sx={{ textTransform: 'none', fontSize: '0.72rem' }}
          >
            View run
          </Button>
        )}
      </Box>
      {actionable && (
        <Box
          sx={{
            display: 'flex',
            gap: 0.75,
            flexWrap: 'wrap',
            justifyContent: 'flex-end',
            mt: 0.75,
          }}
        >
          <Button
            size="small"
            disabled={busy}
            startIcon={<RateReviewOutlinedIcon sx={{ fontSize: 14 }} />}
            onClick={() => {
              setRejecting((v) => !v);
              setText('');
            }}
            sx={{ textTransform: 'none', color: 'var(--text-secondary)', fontSize: '0.72rem' }}
          >
            Reject with feedback
          </Button>
          {remaining > 1 && (
            <Button
              size="small"
              variant="outlined"
              disabled={busy}
              startIcon={<FastForwardIcon sx={{ fontSize: 14 }} />}
              onClick={() => void run(() => onApprove(s, true))}
              sx={{
                textTransform: 'none',
                fontSize: '0.72rem',
                color: 'var(--text-primary)',
                borderColor: 'var(--border)',
              }}
            >
              Approve remaining ({remaining})
            </Button>
          )}
          <Button
            variant="contained"
            size="small"
            disabled={busy}
            startIcon={
              busy ? (
                <CircularProgress size={12} />
              ) : s.status === 'failed' ? (
                <ReplayIcon sx={{ fontSize: 14 }} />
              ) : (
                <PlayArrowIcon sx={{ fontSize: 14 }} />
              )
            }
            onClick={() => void run(() => onApprove(s, false))}
            sx={{ textTransform: 'none', fontSize: '0.72rem' }}
          >
            {s.status === 'failed' ? 'Retry' : 'Approve & run'}
          </Button>
        </Box>
      )}
      {s.result && (
        <Typography
          sx={{
            fontSize: '0.78rem',
            mt: 0.75,
            whiteSpace: 'pre-wrap',
            color: 'var(--text-primary)',
            ...(withTitle
              ? {
                  display: '-webkit-box',
                  WebkitLineClamp: 6,
                  WebkitBoxOrient: 'vertical',
                  overflow: 'hidden',
                }
              : {}),
          }}
        >
          {s.result}
        </Typography>
      )}
      {s.approved_at && (
        <Typography sx={{ fontSize: '0.62rem', mt: 0.5, color: 'var(--text-secondary)' }}>
          approved {ago(s.approved_at)}
          {s.approved_revision ? ` on v${s.approved_revision}` : ''}
          {s.agent_laui && agentName ? ` · run by ${agentName(s.agent_laui)}` : ''}
          {s.finished_at ? ` · finished ${ago(s.finished_at)}` : ''}
        </Typography>
      )}
      {rejecting && (
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mt: 1 }}>
          <TextField
            size="small"
            fullWidth
            autoFocus
            placeholder="What should change in this step?"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && text.trim()) reject();
            }}
          />
          <Button
            variant="contained"
            size="small"
            disabled={busy || !text.trim()}
            startIcon={busy ? <CircularProgress size={12} /> : undefined}
            onClick={reject}
            sx={{ textTransform: 'none', bgcolor: '#8b5cf6', '&:hover': { bgcolor: '#7c3aed' } }}
          >
            Revise
          </Button>
          <IconButton size="small" onClick={() => setRejecting(false)}>
            <CloseIcon sx={{ fontSize: 16 }} />
          </IconButton>
        </Box>
      )}
    </Box>
  );
}

/** The plan document: markdown (+ mermaid) with a StepBar under each step's heading. */
export default function PlanDoc({
  body,
  note,
  ...actions
}: StepActions & { body: string; note?: string }) {
  const { steps } = actions;
  const headings = new Set(
    [...body.matchAll(/^#{1,2}\s+(.+?)\s*#*\s*$/gm)].map((m) => normTitle(m[1])),
  );
  const unplaced = steps.filter((s) => !headings.has(normTitle(s.title)));
  const doneCount = steps.filter((s) => s.status === 'done').length;

  // `## heading` → heading + its step bar. Stable component identity (so the
  // reader isn't remounted on every render); the bar is read fresh from the ref.
  const barRef = useRef<(title: string) => ReactNode>(() => null);
  barRef.current = (title) => {
    const s = steps.find((x) => normTitle(x.title) === normTitle(title));
    return s ? <StepBar step={s} {...actions} /> : null;
  };
  const components = useMemo(
    () => ({
      h2: ({
        node: _node,
        children,
        ...props
      }: {
        node?: unknown;
        children?: ReactNode;
        [k: string]: any;
      }) => (
        <>
          <h2 {...props}>{children}</h2>
          {barRef.current(textOf(children))}
        </>
      ),
    }),
    [],
  );

  return (
    <Box>
      {steps.length > 0 && (
        <Box sx={{ mb: 1, px: 2 }}>
          <Typography
            sx={{
              fontSize: '0.72rem',
              fontWeight: 700,
              color: 'var(--text-secondary)',
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
            }}
          >
            Plan · {doneCount} of {steps.length} steps done{note ? ` · ${note}` : ''}
          </Typography>
          {/* a declared step whose heading isn't in this version still gets its bar */}
          {unplaced.map((s) => (
            <StepBar key={s.id} step={s} withTitle {...actions} />
          ))}
        </Box>
      )}
      <MarkdownRenderer content={body} showToc={false} components={components} />
    </Box>
  );
}

/** A plan card's live step state: loaded with its open change requests, polled
 *  while a step is running or queued, refetched when `refreshKey` changes. */
export function usePlanSteps(wikiLaui: string | undefined, refreshKey: number) {
  const [steps, setSteps] = useState<WikiStep[]>([]);
  const [revising, setRevising] = useState<Set<string>>(new Set());

  const load = useCallback(async () => {
    if (!wikiLaui) return;
    try {
      const [card, crs]: [any, any] = await Promise.all([
        getCatalogItemById(wikiLaui),
        getChildCatalogNodesByType(wikiLaui, 'doc_cr', 'view', false, 1, 200),
      ]);
      setSteps(Array.isArray(card?.steps) ? card.steps : []);
      setRevising(
        new Set(
          ((crs?.items ?? []) as { item: CR }[])
            .filter((n) => n.item.status === 'open')
            .map((n) => normTitle(n.item.anchor)),
        ),
      );
    } catch {
      /* keep the last known state */
    }
  }, [wikiLaui]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const live = steps.some((s) => s.status === 'running' || s.status === 'approved');
  useEffect(() => {
    if (!live) return;
    const id = window.setInterval(() => void load(), 4000);
    return () => window.clearInterval(id);
  }, [live, load]);

  return { steps, setSteps, revising, setRevising };
}

/** The plan inline in agent chat (plan mode). */
export function ChatPlanCard({
  body,
  note,
  ...actions
}: StepActions & { body: string; note?: string }) {
  return (
    <Box
      sx={{
        border: '1px solid var(--border-color, rgba(var(--color-text-base), 0.12))',
        borderRadius: 2,
        overflow: 'hidden',
        mb: 3,
      }}
    >
      <Box
        sx={{
          px: 2,
          py: 1,
          bgcolor: 'var(--bg-secondary, rgba(var(--color-text-base), 0.03))',
          borderBottom: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
        }}
      >
        <Typography
          sx={{
            fontSize: '0.72rem',
            fontWeight: 700,
            letterSpacing: '0.06em',
            color: 'var(--accent, #7c3aed)',
          }}
        >
          PLAN — review each step, then approve it to run
        </Typography>
      </Box>
      <Box sx={{ py: 1 }}>
        <PlanDoc body={body} note={note} {...actions} />
      </Box>
    </Box>
  );
}

/** The plan's steps as a side list in the chat — approve/reject from here too. */
export function PlanStepsRail({
  onShowPlan,
  wikiLaui,
  turns,
  ...actions
}: StepActions & { onShowPlan: () => void; wikiLaui: string; turns: TranscriptTurn[] }) {
  const { steps } = actions;
  const done = steps.filter((s) => s.status === 'done').length;
  const items = useMemo(() => runArtifacts(turns), [turns]);
  return (
    <Box sx={{ p: 1.5 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', mb: 0.5 }}>
        <Typography
          sx={{
            fontSize: '0.7rem',
            fontWeight: 700,
            letterSpacing: '0.06em',
            color: 'var(--text-secondary)',
            flex: 1,
          }}
        >
          PLAN STEPS · {done}/{steps.length} DONE
        </Typography>
        <Button
          size="small"
          onClick={onShowPlan}
          sx={{ textTransform: 'none', fontSize: '0.7rem', minWidth: 0 }}
        >
          View plan
        </Button>
      </Box>
      {steps.length === 0 && (
        <Typography sx={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
          No steps declared yet.
        </Typography>
      )}
      {steps.map((s) => (
        <StepBar key={s.id} step={s} withTitle {...actions} />
      ))}
      <Button
        size="small"
        component="a"
        href={mailboxCardHref(wikiLaui)}
        target="_blank"
        rel="noopener noreferrer"
        startIcon={<LaunchIcon sx={{ fontSize: 14 }} />}
        sx={{ textTransform: 'none', fontSize: '0.72rem', mt: 1 }}
      >
        Open plan doc (versions, comments)
      </Button>
      <RunItemChips items={items} label="ITEMS IN THIS CHAT" />
    </Box>
  );
}

/** The step titles an approval prompt asked to run (backend manage._step_prompt). */
export const approvedTitles = (prompt: string) =>
  [...prompt.matchAll(/STEP \d+ of \d+: "([^"]+)"/g)].map((m) => m[1]);
export const isApprovalPrompt = (content: string) => content.startsWith('You are executing ');

// A message typed in a run's tab is tagged with that run, so it (and the agent's
// reply) is filed back under the same tab — and the agent knows which step it is about.
const RUN_TAG = /^\[re: run (\d+) — [^\]]*\] /;
export const tagRunMessage = (runKey: string, titles: string[], text: string) =>
  `[re: run ${runKey.slice(4)} — ${titles.join(', ')}] ${text}`;
export const taggedRun = (content: string) => {
  const m = content.match(RUN_TAG);
  return m ? `run:${m[1]}` : null;
};
export const untagRun = (content: string) => content.replace(RUN_TAG, '');

type RunItem = { laui: string; name: string; type: string; created: boolean; ran: boolean };
const SKIP_TYPES = ['doc_wiki', 'doc_cr'];

/** Catalog items a run created, ran or looked up (tasks it found, items it opened),
 *  read from its tool calls + results. */
export function runArtifacts(turns: TranscriptTurn[]) {
  const out = new Map<string, RunItem>();
  const add = (laui?: string, name?: string, type?: string, flag?: 'created' | 'ran') => {
    if (!laui || (type && SKIP_TYPES.includes(type))) return;
    const prev = out.get(String(laui));
    out.set(String(laui), {
      laui,
      name: name ?? prev?.name ?? laui,
      type: type ?? prev?.type ?? 'item',
      created: !!prev?.created || flag === 'created',
      ran: !!prev?.ran || flag === 'ran',
    });
  };
  for (let i = 0; i < turns.length; i++) {
    const m = turns[i].meta;
    if (m?.kind !== 'tool_call' || !m.tool) continue;
    const a = (m.args ?? {}) as Record<string, any>;
    const res = turns
      .slice(i + 1, i + 4)
      .find((t) => t.meta?.kind === 'tool_result' && t.meta.tool === m.tool);
    let r: Record<string, any> = {};
    try {
      r = JSON.parse(res?.meta?.result ?? '{}') ?? {};
    } catch {
      /* not JSON — nothing to link */
    }
    if (r.error || r.status === 'error') continue;
    if (['create_task', 'create_catalog_item', 'create_action'].includes(m.tool)) {
      const spec = a.task_data ?? a;
      const type =
        spec.item_type ??
        (m.tool === 'create_task' ? 'task' : m.tool === 'create_action' ? 'action' : 'item');
      add(r.item_laui ?? r.laui ?? r.task_laui ?? r.item?.laui, spec.name, type, 'created');
    } else if (m.tool === 'run_task' && a.task_laui) {
      add(a.task_laui, undefined, 'task', 'ran');
    } else if (m.tool === 'get_catalog_item' && a.item_laui) {
      add(a.item_laui, r.name, r.item_type);
    } else if (m.tool === 'get_children' && Array.isArray(r.items)) {
      // only tasks — a folder listing of anything else is noise
      for (const n of r.items as { item?: Record<string, any> }[]) {
        if (String(n.item?.item_type ?? '').startsWith('task'))
          add(n.item?.laui, n.item?.name, n.item?.item_type);
      }
    }
  }
  return [...out.values()];
}

const itemHref = (x: { laui: string; name: string; type: string }) =>
  `/path?${new URLSearchParams({ laui: x.laui, itemtype: x.type, itemname: x.name })}`;

// The plan card in the Mailbox (versions, comments), keeping the current team.
const mailboxCardHref = (card: string) => {
  const q = new URLSearchParams(window.location.search);
  return `/agents?${new URLSearchParams({ view: 'mailbox', ...(q.get('team') ? { team: q.get('team')! } : {}), card })}`;
};

/** Links to the items a run touched; each opens in a new tab. */
export function RunItemChips({ items, label }: { items: RunItem[]; label: string }) {
  if (!items.length) return null;
  return (
    <Box>
      <Typography
        sx={{
          fontSize: '0.66rem',
          fontWeight: 700,
          color: 'var(--text-secondary)',
          mt: 1,
          mb: 0.5,
        }}
      >
        {label}
      </Typography>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
        {items.map((x) => (
          <Chip
            key={x.laui}
            component="a"
            href={itemHref(x)}
            target="_blank"
            rel="noopener noreferrer"
            clickable
            size="small"
            icon={<LaunchIcon sx={{ fontSize: 13 }} />}
            label={`${x.type.split('.')[0]} · ${x.name}${x.created ? ' · created' : ''}${x.ran ? ' · ran' : ''}`}
            sx={{ fontSize: '0.72rem', maxWidth: '100%' }}
          />
        ))}
      </Box>
    </Box>
  );
}

const runBubbleSx = {
  alignSelf: 'flex-end',
  maxWidth: '85%',
  px: 1.5,
  py: 0.9,
  borderRadius: 2.5,
  bgcolor: 'var(--bg-tertiary)',
  border: '1px solid var(--border-color)',
  fontSize: '0.85rem',
  whiteSpace: 'pre-wrap' as const,
};

/** One step's run (its approval, any retries and follow-up messages), in its own
 *  chat tab: the steps it covers (live status + result) and everything that
 *  happened for them — approvals, your messages, tool calls with results, replies. */
export function StepRunView({
  titles,
  turns,
  steps,
  running,
  queued = [],
}: {
  titles: string[];
  turns: TranscriptTurn[];
  steps: WikiStep[];
  running: boolean;
  queued?: string[];
}) {
  const covered = titles.map(
    (t) =>
      steps.find((s) => normTitle(s.title) === normTitle(t)) ??
      ({ id: t, title: t, status: 'running' } as WikiStep),
  );
  const artifacts = runArtifacts(turns);
  const rows: ReactNode[] = [];
  let approvals = 0;
  for (let i = 0; i < turns.length; i++) {
    const t = turns[i];
    const key = `${t.thread_laui}-${t.turn_index}`;
    if (t.role === 'user') {
      if (isApprovalPrompt(t.content)) {
        rows.push(
          <Typography
            key={key}
            sx={{
              fontSize: '0.72rem',
              fontWeight: 600,
              color: approvals ? '#d97706' : '#16a34a',
              mt: approvals ? 1.5 : 0,
            }}
          >
            {approvals ? '↻ Retried' : '✓ Approved'} — run {approvedTitles(t.content).join(' → ')}
          </Typography>,
        );
        approvals += 1;
      } else {
        rows.push(
          <Box key={key} sx={runBubbleSx}>
            {untagRun(t.content)}
          </Box>,
        );
      }
    } else if (t.meta?.kind === 'tool_call') {
      const next = turns[i + 1];
      rows.push(
        <ToolCallRow
          key={key}
          call={t}
          result={next?.meta?.kind === 'tool_result' ? next : undefined}
        />,
      );
    } else if (t.role === 'assistant' && t.content) {
      rows.push(
        <Box
          key={key}
          sx={{ fontSize: '0.85rem', color: 'var(--text-primary)', '& p': { my: 0.5 } }}
        >
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ pre: MarkdownPre }}>
            {t.content}
          </ReactMarkdown>
        </Box>,
      );
    }
  }
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
      {covered.map((s) => {
        const chip = STEP_CHIP[s.status] ?? STEP_CHIP.pending;
        return (
          <Box
            key={s.id}
            sx={{
              p: 1.25,
              borderRadius: 1.5,
              border: `1px solid ${chip.color}40`,
              bgcolor: `${chip.color}0d`,
            }}
          >
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Typography
                sx={{ fontSize: '0.9rem', fontWeight: 700, color: 'var(--text-primary)', flex: 1 }}
              >
                {s.title}
              </Typography>
              <Chip
                label={chip.label}
                size="small"
                sx={{ height: 18, fontSize: '0.6rem', bgcolor: chip.color, color: '#fff' }}
              />
            </Box>
            {s.result && (
              <Typography
                sx={{
                  fontSize: '0.8rem',
                  mt: 0.75,
                  whiteSpace: 'pre-wrap',
                  color: 'var(--text-primary)',
                }}
              >
                {s.result}
              </Typography>
            )}
          </Box>
        );
      })}
      <RunItemChips items={artifacts} label="ITEMS THIS RUN CREATED, RAN OR USED" />
      <Typography
        sx={{ fontSize: '0.66rem', fontWeight: 700, color: 'var(--text-secondary)', mt: 1 }}
      >
        ACTIVITY
      </Typography>
      {rows.length ? (
        rows
      ) : (
        <Typography sx={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
          {running ? 'Starting…' : 'No activity recorded.'}
        </Typography>
      )}
      {queued.map((c, i) => (
        <Box key={`q-${i}`} sx={{ ...runBubbleSx, opacity: 0.6 }}>
          {untagRun(c)}
        </Box>
      ))}
      {running && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
          <CircularProgress size={12} thickness={6} sx={{ color: '#2563eb' }} />
          <Typography
            sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)', fontStyle: 'italic' }}
          >
            working…
          </Typography>
        </Box>
      )}
    </Box>
  );
}
