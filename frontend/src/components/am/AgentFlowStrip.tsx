/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import ErrorIcon from '@mui/icons-material/Error';
import PauseCircleIcon from '@mui/icons-material/PauseCircle';
import { Box, CircularProgress, Typography } from '@mui/material';

import type { ThreadState, TranscriptTurn } from '@/services/am.service';

export type FlowStatus = 'pending' | 'active' | 'done' | 'error';

export interface FlowNode {
  key: string;
  label: string;
  status: FlowStatus;
}

/**
 * Derives the current lead → subagent(s) → approval pipeline entirely from
 * the transcript's meta tags (subagent_start/end, approval_request/decision)
 * — no fixed subagent list, whatever the agent actually delegated to shows
 * up here, in the order it first appeared.
 */
export function buildFlow(
  turns: TranscriptTurn[],
  state: ThreadState | undefined,
  busy: boolean,
  leadLabel: string,
): FlowNode[] {
  const order: string[] = [];
  const done: Record<string, boolean> = {};
  let approvalSeen = false;
  for (const t of turns) {
    const sub = t.meta?.subagent;
    if (sub) {
      if (!order.includes(sub)) order.push(sub);
      if (t.meta?.kind === 'subagent_end') done[sub] = true;
    }
    if (t.meta?.kind === 'approval_request' || t.meta?.kind === 'approval_decision')
      approvalSeen = true;
  }

  const keys = [
    '__lead',
    ...order,
    ...(approvalSeen || state === 'awaiting_handover' ? ['__approval'] : []),
  ];

  // The lead is "active" only when the run is busy and the most recent turn
  // isn't inside a still-running subagent (i.e. the lead itself is working).
  let leadActive = false;
  if (busy && state !== 'awaiting_handover') {
    const last = turns[turns.length - 1];
    const lastSub = last?.meta?.subagent;
    leadActive = !(lastSub && !done[lastSub]);
  }

  const hasStarted = turns.length > 0;
  let lastReachedIdx = -1;
  const nodes: FlowNode[] = keys.map((key, idx) => {
    const label = key === '__lead' ? leadLabel : key === '__approval' ? 'Approval' : key;
    let status: FlowStatus = 'pending';
    if (key === '__lead') {
      if (leadActive) status = 'active';
      else if (hasStarted) status = 'done';
    } else if (key === '__approval') {
      if (state === 'awaiting_handover') status = 'active';
      else if (approvalSeen) status = 'done';
    } else {
      // A delegated subagent: only "done" once its subagent_end turn arrives.
      // Until then it's actively running (if the thread is still busy) rather
      // than prematurely ticked off.
      if (done[key]) status = 'done';
      else if (busy) status = 'active';
    }
    if (status !== 'pending') lastReachedIdx = idx;
    return { key, label, status };
  });

  if (state === 'error' && lastReachedIdx >= 0) {
    nodes[lastReachedIdx] = { ...nodes[lastReachedIdx], status: 'error' };
  }
  return nodes;
}

const DOT_COLOR: Record<FlowStatus, string> = {
  pending: 'var(--text-secondary)',
  active: '#2563eb',
  done: '#16a34a',
  error: '#dc2626',
};

function NodeIcon({ status }: { status: FlowStatus }) {
  if (status === 'active')
    return <CircularProgress size={12} thickness={6} sx={{ color: DOT_COLOR.active }} />;
  if (status === 'done') return <CheckCircleIcon sx={{ fontSize: 14, color: DOT_COLOR.done }} />;
  if (status === 'error') return <ErrorIcon sx={{ fontSize: 14, color: DOT_COLOR.error }} />;
  return (
    <Box
      sx={{
        width: 10,
        height: 10,
        borderRadius: '50%',
        border: '2px solid var(--text-secondary)',
        opacity: 0.5,
      }}
    />
  );
}

/** A compact "where are we right now" strip: lead → each delegated subagent
 *  (in the order first delegated to) → approval, if reached. Purely a
 *  read-out of the transcript's meta tags — nothing new to persist. */
export default function AgentFlowStrip({ nodes }: { nodes: FlowNode[] }) {
  if (nodes.length < 2) return null; // nothing delegated/approval-gated yet — not worth showing
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: 0.5,
        px: 2.5,
        py: 0.75,
        borderBottom: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
        bgcolor: 'var(--bg-secondary, rgba(var(--color-text-base), 0.02))',
      }}
    >
      {nodes.map((n, i) => (
        <Box key={n.key} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
          {i > 0 && (
            <Typography
              sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)', opacity: 0.6, mx: 0.25 }}
            >
              →
            </Typography>
          )}
          <Box
            sx={{
              display: 'flex',
              alignItems: 'center',
              gap: 0.5,
              px: 1,
              py: 0.35,
              borderRadius: 4,
              border: `1px solid ${n.status === 'pending' ? 'var(--border-color, rgba(var(--color-text-base), 0.12))' : DOT_COLOR[n.status]}`,
              bgcolor: n.status === 'active' ? 'rgba(37,99,235,0.08)' : 'transparent',
              opacity: n.status === 'pending' ? 0.55 : 1,
            }}
          >
            {n.key === '__approval' && n.status === 'pending' ? (
              <PauseCircleIcon sx={{ fontSize: 14, color: 'var(--text-secondary)' }} />
            ) : (
              <NodeIcon status={n.status} />
            )}
            <Typography
              sx={{
                fontSize: '0.72rem',
                fontWeight: n.status === 'active' ? 700 : 500,
                color: n.status === 'pending' ? 'var(--text-secondary)' : 'var(--text-primary)',
              }}
            >
              {n.label}
            </Typography>
          </Box>
        </Box>
      ))}
    </Box>
  );
}
