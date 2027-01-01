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
import { Box, Collapse, Typography } from '@mui/material';

import type { TranscriptTurn } from '@/services/am.service';

interface Props {
  subagentName: string;
  /** Every turn attributed to this subagent (its own tool calls + the
   *  subagent_start/subagent_end bracket turns), in order. */
  turns: TranscriptTurn[];
  running: boolean;
}

/**
 * One collapsible block for a single delegated subagent run, nested under the
 * main agent's chat. Click to expand and see exactly what that subagent did —
 * its own tool calls and the result it reported back to the lead agent.
 */
export default function SubagentActivityBlock({ subagentName, turns, running }: Props) {
  const [open, setOpen] = useState(false);

  const startTurn = turns.find((t) => t.meta?.kind === 'subagent_start');
  const endTurn = turns.find((t) => t.meta?.kind === 'subagent_end');
  const description = startTurn?.meta?.description;
  const activity = turns.filter(
    (t) => t.meta?.kind !== 'subagent_start' && t.meta?.kind !== 'subagent_end',
  );

  return (
    <Box
      sx={{
        my: 0.75,
        border: '1px solid var(--border-color, rgba(124,58,237,0.25))',
        borderRadius: 1.5,
        overflow: 'hidden',
        maxWidth: '92%',
      }}
    >
      <Box
        onClick={() => setOpen((o) => !o)}
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 0.75,
          px: 1.25,
          py: 0.6,
          cursor: 'pointer',
          bgcolor: 'var(--bg-secondary, rgba(124,58,237,0.06))',
          '&:hover': { bgcolor: 'rgba(124,58,237,0.12)' },
        }}
      >
        <SmartToyOutlinedIcon sx={{ fontSize: 16, color: 'var(--accent, #7c3aed)' }} />
        <Typography sx={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-primary)' }}>
          {subagentName}
        </Typography>
        {!endTurn && running && (
          <Typography
            sx={{ fontSize: '0.68rem', color: 'var(--text-secondary)', fontStyle: 'italic' }}
          >
            working…
          </Typography>
        )}
        {endTurn && <Typography sx={{ fontSize: '0.68rem', color: '#16a34a' }}>done</Typography>}
        <Box sx={{ flex: 1 }} />
        <ExpandMoreIcon
          sx={{
            fontSize: 18,
            color: 'var(--text-secondary)',
            transform: open ? 'rotate(180deg)' : 'none',
            transition: 'transform 0.15s',
          }}
        />
      </Box>
      {description && (
        <Typography
          sx={{
            fontSize: '0.72rem',
            color: 'var(--text-secondary)',
            px: 1.25,
            pt: 0.6,
            fontStyle: 'italic',
          }}
        >
          {description}
        </Typography>
      )}
      <Collapse in={open}>
        <Box sx={{ px: 1.25, py: 1, display: 'flex', flexDirection: 'column', gap: 0.5 }}>
          {activity.length === 0 && (
            <Typography sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
              No tool activity yet.
            </Typography>
          )}
          {activity.map((t) => (
            <Box
              key={`${t.thread_laui}-${t.turn_index}`}
              sx={{
                fontFamily: 'var(--font-mono)',
                fontSize: '0.7rem',
                color: 'var(--text-secondary)',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
              }}
            >
              {t.content}
            </Box>
          ))}
          {endTurn?.meta?.result && (
            <Box
              sx={{
                mt: 0.5,
                pt: 0.5,
                borderTop: '1px dashed var(--border-color, rgba(var(--color-text-base), 0.1))',
                fontSize: '0.75rem',
                color: 'var(--text-primary)',
                whiteSpace: 'pre-wrap',
              }}
            >
              <strong style={{ fontSize: '0.68rem', color: 'var(--text-secondary)' }}>
                Result:{' '}
              </strong>
              {endTurn.meta.result}
            </Box>
          )}
        </Box>
      </Collapse>
    </Box>
  );
}
