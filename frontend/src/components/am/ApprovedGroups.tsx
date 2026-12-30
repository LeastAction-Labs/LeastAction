/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useState } from 'react';

import { Box, Button, Chip, TextField, Typography } from '@mui/material';

import { QuickSearch } from '@/components/ui';
import type { AutoApprovePost } from '@/services/am.service';

/** Same rule as the backend (auto_approve.py): an id, never a channel name. */
const CHANNEL_ID = /^[CGD][A-Z0-9]{7,}$/;

interface Picked {
  laui: string;
  name: string;
}

const pick = (item: unknown): Picked | null => {
  const it = item as Partial<Picked> | null;
  return it?.laui ? { laui: it.laui, name: it.name ?? it.laui } : null;
};

/**
 * The chat groups an agent may post to without approval. Each entry is one action,
 * one connection and one channel; every other external action still waits.
 */
export default function ApprovedGroups({
  value,
  onChange,
  onDraft,
}: {
  value: AutoApprovePost[];
  onChange: (next: AutoApprovePost[]) => void;
  /** True while a group is filled in but not added, so it is not lost on save. */
  onDraft: (unsaved: boolean) => void;
}) {
  const [action, setAction] = useState<Picked | null>(null);
  const [connection, setConnection] = useState<Picked | null>(null);
  const [channel, setChannel] = useState('');
  const [label, setLabel] = useState('');
  const [round, setRound] = useState(0); // remounts the pickers to clear them

  const id = channel.trim();
  const badChannel = !!id && !CHANNEL_ID.test(id);
  const draft = !!(action || connection || id || label.trim());
  useEffect(() => onDraft(draft), [draft, onDraft]);

  const clear = () => {
    setAction(null);
    setConnection(null);
    setChannel('');
    setLabel('');
    setRound((n) => n + 1);
  };

  const add = () => {
    if (!action || !connection || !id || badChannel) return;
    const rule: AutoApprovePost = {
      action_laui: action.laui,
      connection_laui: connection.laui,
      channel: id,
      label: label.trim() || undefined,
    };
    const same = (r: AutoApprovePost) =>
      r.action_laui === rule.action_laui &&
      r.connection_laui === rule.connection_laui &&
      r.channel === rule.channel;
    onChange([...value.filter((r) => !same(r)), rule]);
    clear();
  };

  return (
    <Box sx={{ mt: 1 }}>
      <Typography sx={{ fontSize: '0.8rem', fontWeight: 600 }}>
        Groups it may post to without approval
      </Typography>
      <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)', mb: 0.75 }}>
        The agent writes these messages and nobody checks them first, so list internal groups only.
        Everything else still waits for approval.
      </Typography>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, mb: value.length ? 1 : 0 }}>
        {value.map((r) => (
          <Chip
            key={`${r.action_laui}:${r.connection_laui}:${r.channel}`}
            size="small"
            label={r.label ? `${r.label} · ${r.channel}` : r.channel}
            onDelete={() => onChange(value.filter((x) => x !== r))}
          />
        ))}
      </Box>
      <Box key={round} sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1 }}>
        <QuickSearch
          label="Action"
          placeholder="SlackPostMessage"
          filters={{ item_type: 'action' }}
          ignoreProjectScope
          onSelect={(it) => setAction(pick(it))}
        />
        <QuickSearch
          label="Slack connection"
          filters={{ item_type: 'connection.slack' }}
          ignoreProjectScope
          onSelect={(it) => setConnection(pick(it))}
        />
        <TextField
          size="small"
          label="Channel ID"
          placeholder="C0123ABCD"
          value={channel}
          error={badChannel}
          helperText={badChannel ? 'Use the ID from the channel’s details in Slack, not its name.' : ' '}
          onChange={(e) => setChannel(e.target.value)}
        />
        <TextField
          size="small"
          label="Group name (optional)"
          placeholder="#data-internal"
          value={label}
          onChange={(e) => setLabel(e.target.value)}
        />
      </Box>
      <Button
        size="small"
        variant="outlined"
        disabled={!action || !connection || !id || badChannel}
        onClick={add}
      >
        Add group
      </Button>
      {draft && (
        <Button size="small" onClick={clear} sx={{ ml: 1 }}>
          Clear
        </Button>
      )}
    </Box>
  );
}
