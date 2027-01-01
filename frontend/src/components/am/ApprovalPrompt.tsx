/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useState } from 'react';

import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import HighlightOffIcon from '@mui/icons-material/HighlightOff';
import PauseCircleOutlineIcon from '@mui/icons-material/PauseCircleOutline';
import { Box, Button, TextField, Typography } from '@mui/material';

import { type PendingApproval, runAgentTask } from '@/services/am.service';

interface Props {
  agentTaskLaui: string;
  threadId: string;
  actions: PendingApproval[];
  onResolved: () => void;
}

/**
 * A hard approval gate: the thread is paused (state = awaiting_handover)
 * because one or more of its tool calls were marked requires_approval on the
 * agent's tool allowlist. Nothing was executed yet — Approve resumes the run
 * and lets it through; Reject resumes with the call skipped and the model
 * told why.
 */
export default function ApprovalPrompt({ agentTaskLaui, threadId, actions, onResolved }: Props) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  const decide = async (decision: 'approve' | 'reject') => {
    setBusy(true);
    try {
      await runAgentTask(agentTaskLaui, {
        thread_laui: threadId,
        approval_decision: decision,
        message: message.trim() || undefined,
      });
      onResolved();
    } finally {
      setBusy(false);
    }
  };

  return (
    <Box
      sx={{
        my: 1,
        p: 1.5,
        border: '1px solid #d97706',
        borderRadius: 1.5,
        bgcolor: 'rgba(217,119,6,0.08)',
        maxWidth: '92%',
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mb: 0.75 }}>
        <PauseCircleOutlineIcon sx={{ fontSize: 18, color: '#d97706' }} />
        <Typography sx={{ fontSize: '0.8rem', fontWeight: 700, color: '#d97706' }}>
          Approval required
        </Typography>
      </Box>
      {actions.map((a, i) => (
        <Box key={i} sx={{ mb: 0.75 }}>
          <Typography sx={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-primary)' }}>
            {a.tool}
          </Typography>
          {a.description && (
            <Typography
              sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)', whiteSpace: 'pre-wrap' }}
            >
              {a.description}
            </Typography>
          )}
          {a.args && (
            <Box
              component="pre"
              sx={{
                m: 0,
                mt: 0.4,
                fontFamily: 'var(--font-mono)',
                fontSize: '0.68rem',
                color: 'var(--text-secondary)',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
              }}
            >
              {JSON.stringify(a.args, null, 2)}
            </Box>
          )}
        </Box>
      ))}
      <TextField
        size="small"
        fullWidth
        placeholder="Optional note (shown to the agent on reject)…"
        value={message}
        onChange={(e) => setMessage(e.target.value)}
        sx={{ mt: 0.5, mb: 1, '& .MuiInputBase-input': { fontSize: '0.75rem' } }}
      />
      <Box sx={{ display: 'flex', gap: 1 }}>
        <Button
          size="small"
          variant="contained"
          disabled={busy}
          startIcon={<CheckCircleOutlineIcon sx={{ fontSize: 16 }} />}
          onClick={() => void decide('approve')}
          sx={{ bgcolor: '#16a34a', '&:hover': { bgcolor: '#15803d' } }}
        >
          Approve
        </Button>
        <Button
          size="small"
          variant="outlined"
          disabled={busy}
          startIcon={<HighlightOffIcon sx={{ fontSize: 16 }} />}
          onClick={() => void decide('reject')}
          color="error"
        >
          Reject
        </Button>
      </Box>
    </Box>
  );
}
