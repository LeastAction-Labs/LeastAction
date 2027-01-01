/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// The "ask instead of guess" widget — one row per point an agent wasn't
// confident enough to decide on its own. Modeled on how Claude asks a
// clarifying question mid-task: a short prompt, a few one-click candidate
// answers, and a free-text fallback. Answers are NOT applied from here — like
// every other reply, they go back to the agent as a normal chat message
// (pushToThread), and the agent acts on them with its own tools. That keeps the
// AI in the loop on what was decided instead of a UI mutation happening behind
// its back. Answering is not all-or-nothing: fill in as many as you have
// answers for and send — whatever's left stays pending for next time.
//
// Domain-free: callers map their own question shape onto ClarifyItem and supply
// `buildMessage` when the agent needs more than the question text to act on an
// answer (e.g. a document field's placeholder id).
import { useState } from 'react';

import HelpOutlineIcon from '@mui/icons-material/HelpOutline';
import ReportProblemOutlined from '@mui/icons-material/ReportProblemOutlined';
import SearchOffIcon from '@mui/icons-material/SearchOff';
import SendIcon from '@mui/icons-material/Send';
import { Box, Button, Chip, CircularProgress, Stack, TextField, Typography } from '@mui/material';

import { pushToThread } from '@/services/am.service';

export interface ClarifyOption {
  label: string;
  description?: string;
}

/** One thing the agent is asking about. */
export interface ClarifyItem {
  id: string;
  /** Short name of what is being asked about — a field, a setting, a step. */
  label?: string;
  /** The question itself. */
  prompt: string;
  /** Quoted source text the question came out of, shown for context. */
  context?: string;
  /** One-click candidate answers. Free text is always allowed alongside them. */
  options?: ClarifyOption[];
  /** Why the agent is asking; drives the little status chip. Known values are
   *  `no_evidence`, `conflict` and `low_confidence`; anything else falls back to
   *  the "low confidence" treatment. */
  reason?: string;
}

/** An answered item, as handed to `buildMessage`. */
export interface ClarifyAnswer {
  item: ClarifyItem;
  value: string;
}

const REASON_META: Record<string, { icon: typeof HelpOutlineIcon; label: string }> = {
  no_evidence: { icon: SearchOffIcon, label: 'No source found' },
  conflict: { icon: ReportProblemOutlined, label: 'Sources disagree' },
  low_confidence: { icon: HelpOutlineIcon, label: 'Low confidence' },
};

function defaultMessage(answers: ClarifyAnswer[]): string {
  const lines = answers.map((a) => `- "${a.item.label || a.item.prompt}": ${a.value}`);
  return `Here are my answers to your questions:\n${lines.join('\n')}`;
}

function QuestionRow({
  q,
  value,
  sent,
  disabled,
  accentColor,
  onChange,
}: {
  q: ClarifyItem;
  value: string;
  sent: boolean;
  disabled: boolean;
  accentColor: string;
  onChange: (value: string) => void;
}) {
  const meta = REASON_META[q.reason || ''] || REASON_META.low_confidence;
  const Icon = meta.icon;
  const options = q.options || [];

  return (
    <Box
      sx={{
        p: 1.5,
        borderRadius: 1.5,
        border: '1px solid var(--border-color)',
        bgcolor: 'var(--bg-primary)',
        opacity: sent ? 0.6 : 1,
      }}
    >
      <Stack direction="row" spacing={0.75} alignItems="center" sx={{ mb: 0.5 }}>
        <Icon sx={{ fontSize: 15, color: accentColor }} />
        <Typography
          sx={{ fontSize: '0.7rem', fontWeight: 700, color: accentColor, letterSpacing: '0.02em' }}
        >
          {q.label}
        </Typography>
        <Chip
          size="small"
          label={sent ? 'Sent — waiting on the agent' : meta.label}
          sx={{ height: 17, fontSize: '0.62rem', ml: 'auto' }}
        />
      </Stack>

      <Typography sx={{ fontSize: '0.82rem', mb: q.context ? 0.5 : 1 }}>{q.prompt}</Typography>

      {q.context && (
        <Typography
          sx={{ fontSize: '0.72rem', fontStyle: 'italic', color: 'var(--text-secondary)', mb: 1 }}
        >
          “{q.context.slice(0, 200)}”
        </Typography>
      )}

      {options.length > 0 && (
        <Stack direction="row" spacing={0.5} sx={{ flexWrap: 'wrap', gap: 0.5, mb: 1 }}>
          {options.map((opt) => (
            <Chip
              key={opt.label}
              size="small"
              label={opt.label}
              title={opt.description}
              onClick={() => !disabled && onChange(opt.label)}
              variant={value === opt.label ? 'filled' : 'outlined'}
              sx={{
                cursor: disabled ? 'default' : 'pointer',
                fontSize: '0.72rem',
                ...(value === opt.label ? { bgcolor: accentColor, color: '#fff' } : {}),
              }}
            />
          ))}
        </Stack>
      )}

      <TextField
        size="small"
        fullWidth
        placeholder={options.length ? 'or type your own answer' : 'type the answer'}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        sx={{ '& .MuiInputBase-input': { fontSize: '0.8rem' } }}
      />
    </Box>
  );
}

/**
 * A stack of pending clarification questions with a single "Send" action that
 * relays every filled-in answer to the agent as one chat message. The agent
 * (not this widget) is what actually acts on the answers — so the conversation
 * always has a record of what was decided and why.
 */
export default function ClarifyQuestionsCard({
  questions,
  threadLaui,
  title,
  accentColor = 'var(--accent)',
  buildMessage = defaultMessage,
  onSent,
}: {
  questions: ClarifyItem[];
  /** The agent thread to reply into. Without one, answers have nowhere to go. */
  threadLaui?: string;
  title?: string;
  /** Brand colour for the card's chrome. Defaults to the app accent. */
  accentColor?: string;
  /** Turn the answers into the chat message the agent receives. Override to add
   *  whatever ids/context the agent's tools need in order to apply them. */
  buildMessage?: (answers: ClarifyAnswer[]) => string;
  /** Called after the answers are sent, so the caller can reveal the chat. */
  onSent?: () => void;
}) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [sentIds, setSentIds] = useState<Set<string>>(new Set());
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!questions.length) return null;

  const pending = questions.filter((q) => !sentIds.has(q.id));
  const filledCount = pending.filter((q) => (drafts[q.id] || '').trim()).length;

  const send = async () => {
    if (!threadLaui || filledCount === 0 || sending) return;
    setSending(true);
    setError(null);
    const answered = pending
      .filter((q) => (drafts[q.id] || '').trim())
      .map((q) => ({ item: q, value: drafts[q.id].trim() }));
    try {
      await pushToThread(threadLaui, buildMessage(answered));
      setSentIds((prev) => {
        const next = new Set(prev);
        answered.forEach((a) => next.add(a.item.id));
        return next;
      });
      onSent?.();
    } catch {
      setError('Could not reach the agent — try again.');
    } finally {
      setSending(false);
    }
  };

  return (
    <Box
      sx={{
        border: `1px solid ${accentColor}55`,
        borderRadius: 2,
        overflow: 'hidden',
        bgcolor: 'var(--bg-secondary)',
      }}
    >
      <Stack
        direction="row"
        alignItems="center"
        spacing={1}
        sx={{ px: 1.5, py: 1, borderBottom: '1px solid var(--border-color)' }}
      >
        <HelpOutlineIcon sx={{ fontSize: 16, color: accentColor }} />
        <Typography sx={{ fontSize: '0.8rem', fontWeight: 700 }}>
          {title ||
            `I need your help with ${questions.length} field${questions.length === 1 ? '' : 's'}`}
        </Typography>
      </Stack>
      <Stack spacing={1} sx={{ p: 1.25 }}>
        {questions.map((q) => (
          <QuestionRow
            key={q.id}
            q={q}
            value={drafts[q.id] || ''}
            sent={sentIds.has(q.id)}
            disabled={sending || sentIds.has(q.id)}
            accentColor={accentColor}
            onChange={(v) => setDrafts((prev) => ({ ...prev, [q.id]: v }))}
          />
        ))}
      </Stack>
      <Stack direction="row" alignItems="center" spacing={1} sx={{ px: 1.25, pb: 1.25 }}>
        <Button
          size="small"
          variant="contained"
          startIcon={
            sending ? (
              <CircularProgress size={13} sx={{ color: '#fff' }} />
            ) : (
              <SendIcon sx={{ fontSize: 15 }} />
            )
          }
          disabled={!threadLaui || filledCount === 0 || sending}
          onClick={() => void send()}
          sx={{ textTransform: 'none', fontSize: '0.75rem', bgcolor: accentColor }}
        >
          {sending
            ? 'Sending…'
            : `Send ${filledCount || ''} answer${filledCount === 1 ? '' : 's'}`.trim()}
        </Button>
        {!threadLaui && (
          <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)' }}>
            No agent conversation attached — open this from the chat to answer.
          </Typography>
        )}
        {error && <Typography sx={{ fontSize: '0.7rem', color: '#ef5350' }}>{error}</Typography>}
      </Stack>
    </Box>
  );
}
