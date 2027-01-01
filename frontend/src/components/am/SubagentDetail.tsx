/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useState } from 'react';

import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import SmartToyOutlinedIcon from '@mui/icons-material/SmartToyOutlined';
import { Box, Chip, CircularProgress, Collapse, Typography } from '@mui/material';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

import type { TranscriptTurn } from '@/services/am.service';

/** One tool call plus (once it arrives) the result it returned, collapsed by
 *  default — click the call to reveal what came back. */
export function ToolCallRow({ call, result }: { call: TranscriptTurn; result?: TranscriptTurn }) {
  const [open, setOpen] = useState(false);
  const args = call.meta?.args;
  const resultText = result?.meta?.result ?? result?.content;
  return (
    <Box
      sx={{
        borderRadius: 1,
        bgcolor: 'var(--bg-secondary, rgba(var(--color-text-base), 0.04))',
        overflow: 'hidden',
      }}
    >
      <Box
        onClick={() => result && setOpen((o) => !o)}
        sx={{
          p: 0.75,
          display: 'flex',
          alignItems: 'center',
          gap: 0.5,
          cursor: result ? 'pointer' : 'default',
        }}
      >
        <Typography
          sx={{
            flex: 1,
            fontFamily: 'var(--font-mono)',
            fontSize: '0.72rem',
            fontWeight: 600,
            color: 'var(--text-primary)',
          }}
        >
          {call.meta?.tool ?? call.content}
        </Typography>
        {result ? (
          <ExpandMoreIcon
            sx={{
              fontSize: 16,
              color: 'var(--text-secondary)',
              transform: open ? 'rotate(180deg)' : 'none',
              transition: 'transform 0.15s',
            }}
          />
        ) : (
          <CircularProgress size={11} thickness={6} sx={{ color: '#2563eb' }} />
        )}
      </Box>
      {args && Object.keys(args).length > 0 && (
        <Box
          component="pre"
          sx={{
            m: 0,
            px: 0.75,
            pb: 0.5,
            fontFamily: 'var(--font-mono)',
            fontSize: '0.68rem',
            color: 'var(--text-secondary)',
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
          }}
        >
          {JSON.stringify(args, null, 2)}
        </Box>
      )}
      {result && (
        <Collapse in={open}>
          <Box
            sx={{
              mx: 0.75,
              mb: 0.75,
              p: 0.75,
              borderRadius: 1,
              borderLeft: '2px solid var(--accent, #7c3aed)',
              bgcolor: 'var(--bg-primary, rgba(var(--color-text-base), 0.02))',
              fontFamily: 'var(--font-mono)',
              fontSize: '0.68rem',
              color: 'var(--text-secondary)',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word',
              maxHeight: 320,
              overflow: 'auto',
            }}
          >
            {resultText || '(empty result)'}
          </Box>
        </Collapse>
      )}
    </Box>
  );
}

interface Props {
  name: string;
  /** Every turn attributed to this subagent, in order (its tool calls plus the
   *  subagent_start / subagent_end bracket turns) — across ALL of the lead's
   *  delegations to it, which is why they are re-split into blocks below. */
  turns: TranscriptTurn[];
  running: boolean;
}

/** One delegation to this subagent: the ask, its tool activity, and the report
 *  it sent back. A subagent the lead delegates to repeatedly (one Proposer /
 *  QA pass per section, several rounds each) produces many of these. */
interface DelegationBlock {
  id: string | null;
  start?: TranscriptTurn;
  end?: TranscriptTurn;
  activity: TranscriptTurn[];
}

/**
 * Split a subagent's turns into one block per delegation. Preferred key is
 * ``meta.delegation`` (the delegation's tool-call id, stamped by the deep
 * engine). Turns without it — threads recorded before that existed, or a rare
 * stamping miss — fall back to opening a new block on each ``subagent_start``
 * and attaching later id-less turns to the block still open. Stamped turns
 * never enter a fallback block, so a thread that mixes the two still splits
 * cleanly.
 */
export function groupDelegations(turns: TranscriptTurn[]): DelegationBlock[] {
  const blocks: DelegationBlock[] = [];
  const byId = new Map<string, DelegationBlock>();
  let openAnon: DelegationBlock | null = null;

  const place = (t: TranscriptTurn): DelegationBlock => {
    const id = t.meta?.delegation ?? null;
    if (id) {
      let b = byId.get(id);
      if (!b) {
        b = { id, activity: [] };
        byId.set(id, b);
        blocks.push(b);
      }
      return b;
    }
    // id-less: on a start, open a fresh anonymous block; otherwise attach to the
    // one still open (or open one if a stray turn arrives before any start).
    if (t.meta?.kind === 'subagent_start' || !openAnon) {
      openAnon = { id: null, activity: [] };
      blocks.push(openAnon);
    }
    return openAnon;
  };

  for (const t of turns) {
    const b = place(t);
    if (t.meta?.kind === 'subagent_start') b.start = t;
    else if (t.meta?.kind === 'subagent_end') {
      b.end = t;
      if (b === openAnon) openAnon = null; // that anonymous delegation is closed
    } else b.activity.push(t);
  }
  return blocks;
}

/** Pair each tool call with the result turn that immediately follows it, so the
 *  result can be shown (collapsed) directly under the call it belongs to. */
function pairRows(activity: TranscriptTurn[]): { call: TranscriptTurn; result?: TranscriptTurn }[] {
  const rows: { call: TranscriptTurn; result?: TranscriptTurn }[] = [];
  for (let i = 0; i < activity.length; i++) {
    const t = activity[i];
    if (t.meta?.kind === 'tool_result') continue; // consumed by its call below
    const next = activity[i + 1];
    rows.push({ call: t, result: next?.meta?.kind === 'tool_result' ? next : undefined });
  }
  return rows;
}

/** One delegation rendered: ASKED TO / ACTIVITY / REPORTED BACK. ``live`` is the
 *  latest, still-unfinished block during a run — only it shows a "working…"
 *  spinner. */
function DelegationView({
  block,
  index,
  total,
  live,
}: {
  block: DelegationBlock;
  index: number;
  total: number;
  live: boolean;
}) {
  const rows = pairRows(block.activity);
  const end = block.end;
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
      {total > 1 && (
        <Typography
          sx={{
            fontSize: '0.6rem',
            fontWeight: 700,
            color: 'var(--text-secondary)',
            textTransform: 'uppercase',
            letterSpacing: '0.05em',
            mt: index === 0 ? 0 : 1,
            pt: index === 0 ? 0 : 1,
            borderTop:
              index === 0
                ? 'none'
                : '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
          }}
        >
          Delegation {index + 1} of {total}
        </Typography>
      )}

      {block.start?.meta?.description && (
        <Box
          sx={{
            p: 1,
            borderRadius: 1,
            bgcolor: 'var(--bg-secondary, rgba(124,58,237,0.06))',
            border: '1px solid var(--border-color, rgba(124,58,237,0.18))',
          }}
        >
          <Typography
            sx={{ fontSize: '0.66rem', fontWeight: 700, color: 'var(--text-secondary)', mb: 0.25 }}
          >
            ASKED TO
          </Typography>
          <Typography
            sx={{ fontSize: '0.78rem', color: 'var(--text-primary)', whiteSpace: 'pre-wrap' }}
          >
            {block.start.meta.description}
          </Typography>
        </Box>
      )}

      <Typography sx={{ fontSize: '0.66rem', fontWeight: 700, color: 'var(--text-secondary)' }}>
        ACTIVITY
      </Typography>
      {rows.length === 0 && (
        <Typography sx={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
          No tool activity yet.
        </Typography>
      )}
      {rows.map((r) => (
        <ToolCallRow
          key={`${r.call.thread_laui}-${r.call.turn_index}`}
          call={r.call}
          result={r.result}
        />
      ))}

      {!end && live && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mt: 0.25, px: 0.25 }}>
          <CircularProgress size={12} thickness={6} sx={{ color: '#2563eb' }} />
          <Typography
            sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)', fontStyle: 'italic' }}
          >
            working…
          </Typography>
        </Box>
      )}

      {end?.meta?.result && (
        <Box
          sx={{
            mt: 0.5,
            p: 1,
            borderRadius: 1,
            border: '1px solid var(--border-color, rgba(22,163,74,0.3))',
            bgcolor: 'rgba(22,163,74,0.05)',
          }}
        >
          <Typography
            sx={{ fontSize: '0.66rem', fontWeight: 700, color: 'var(--text-secondary)', mb: 0.25 }}
          >
            REPORTED BACK
          </Typography>
          <Box
            sx={{
              fontSize: '0.82rem',
              color: 'var(--text-primary)',
              '& p': { m: 0, mb: 0.5 },
              '& pre': { whiteSpace: 'pre-wrap', wordBreak: 'break-word' },
            }}
          >
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{end.meta.result}</ReactMarkdown>
          </Box>
        </Box>
      )}
    </Box>
  );
}

/**
 * The full activity of one delegated subagent, shown in its own tab: every
 * delegation the lead made to it, oldest first, each showing what it was asked
 * to do, the tool calls it made (with full, un-truncated arguments), and the
 * result it reported back. Unlike the inline collapsed block, nothing is hidden
 * or clipped here — this is the "click in and see exactly what this subagent
 * did" view.
 */
export default function SubagentDetail({ name, turns, running }: Props) {
  const blocks = groupDelegations(turns);
  // Header state tracks the LATEST delegation, not the first: done once the last
  // block has reported back; still working while it hasn't (during a run).
  const last = blocks[blocks.length - 1];
  const latestDone = !!last?.end;

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
        <SmartToyOutlinedIcon sx={{ fontSize: 18, color: 'var(--accent, #7c3aed)' }} />
        <Typography sx={{ fontSize: '0.9rem', fontWeight: 700, color: 'var(--text-primary)' }}>
          {name}
        </Typography>
        {latestDone ? (
          <Chip
            label="done"
            size="small"
            sx={{ height: 18, fontSize: '0.62rem', color: '#fff', bgcolor: '#16a34a' }}
          />
        ) : running ? (
          <Chip
            label="working…"
            size="small"
            sx={{ height: 18, fontSize: '0.62rem', color: '#fff', bgcolor: '#2563eb' }}
          />
        ) : null}
      </Box>

      {blocks.length === 0 && (
        <Typography sx={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
          No activity yet.
        </Typography>
      )}
      {blocks.map((b, i) => (
        <DelegationView
          key={b.id ?? `anon-${i}`}
          block={b}
          index={i}
          total={blocks.length}
          live={running && i === blocks.length - 1}
        />
      ))}
    </Box>
  );
}
