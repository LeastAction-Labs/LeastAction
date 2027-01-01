/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useState } from 'react';

import CloseIcon from '@mui/icons-material/Close';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import RefreshIcon from '@mui/icons-material/Refresh';
import {
  Box,
  Chip,
  CircularProgress,
  Drawer,
  IconButton,
  Tooltip,
  Typography,
} from '@mui/material';

import EmptyState from '@/components/ui/EmptyState';
import {
  deleteCatalogItem,
  getCatalogItemById,
  getChildCatalogNodesByType,
} from '@/services/catalog.service';

interface MemoryItem {
  laui: string;
  name?: string;
  content?: string;
  sector?: string;
  created_at?: string;
  parent_laui?: string;
}

interface Props {
  open: boolean;
  agentTaskLaui: string;
  agentName?: string;
  onClose: () => void;
}

/**
 * Agent memory surface — browse + delete the medium-term memories the agent has
 * captured about the user/context (catalog `memory` items, scoped by
 * `agent_task_laui`, co-located in `<agent folder>/memory`). Mirrors the Skills
 * panel; memories are written automatically end-of-turn, the human prunes them.
 */
export default function MemoryPanel({ open, agentTaskLaui, agentName, onClose }: Props) {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [busyLaui, setBusyLaui] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      // resolve the agent's `<agent folder>/memory` folder, then list its memory
      // items with get_children (sorted newest-first server-side). The folder can
      // be shared by sibling agents, so scope by agent_task_laui.
      const agent: any = await getCatalogItemById(agentTaskLaui);
      const parent = agent?.parent_laui;
      let memFolder: string | undefined;
      if (parent) {
        const fres = await getChildCatalogNodesByType(
          String(parent),
          'folder.ai',
          'view',
          false,
          1,
          100,
        );
        memFolder = (fres.items ?? []).find((n: any) => n.item?.name === 'memory')?.item?.laui;
      }
      if (!memFolder) {
        setItems([]);
        return;
      }
      const res = await getChildCatalogNodesByType(
        memFolder,
        'memory',
        'view',
        false,
        1,
        200,
        'created_at',
        'desc',
      );
      const got = (res.items ?? [])
        .map((n: any) => n.item as MemoryItem & { agent_task_laui?: string })
        .filter((m: any) => String(m.agent_task_laui ?? '') === String(agentTaskLaui));
      setItems(got);
    } catch {
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [agentTaskLaui]);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  const remove = useCallback(
    async (m: MemoryItem) => {
      if (!m.parent_laui) return;
      setBusyLaui(m.laui);
      try {
        await deleteCatalogItem(m.laui, m.parent_laui);
        await load();
      } finally {
        setBusyLaui(null);
      }
    },
    [load],
  );

  const fmt = (ts?: string) => {
    if (!ts) return '';
    const d = new Date(ts);
    return isNaN(d.getTime()) ? '' : d.toLocaleString();
  };

  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      slotProps={{ paper: { sx: { width: 520, maxWidth: '92vw' } } }}
    >
      <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
        {/* Header */}
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 1,
            px: 2,
            py: 1.5,
            borderBottom: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
          }}
        >
          <Typography sx={{ fontSize: '0.95rem', fontWeight: 700, color: 'var(--text-primary)' }}>
            Memory
          </Typography>
          {agentName && (
            <Typography sx={{ fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
              · {agentName}
            </Typography>
          )}
          <Box sx={{ flex: 1 }} />
          <Tooltip title="Refresh">
            <IconButton size="small" onClick={() => void load()}>
              <RefreshIcon sx={{ fontSize: 18 }} />
            </IconButton>
          </Tooltip>
          <IconButton size="small" onClick={onClose}>
            <CloseIcon sx={{ fontSize: 18 }} />
          </IconButton>
        </Box>

        <Typography sx={{ px: 2, pt: 1.5, fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
          What the agent has remembered about you / your context. Captured automatically at the end
          of a turn; delete anything that's stale or wrong.
        </Typography>

        {/* List */}
        <Box sx={{ flex: 1, overflow: 'auto', p: 2 }}>
          {loading ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', mt: 4 }}>
              <CircularProgress size={22} />
            </Box>
          ) : items.length === 0 ? (
            <EmptyState
              message="No memories yet"
              hint={
                'Tell the agent a durable fact ("for the future, our SLA is 2 hours") and it will appear here.'
              }
            />
          ) : (
            items.map((m) => (
              <Box
                key={m.laui}
                sx={{
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: 1,
                  mb: 1,
                  p: 1.25,
                  borderRadius: 1.5,
                  border: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
                  bgcolor: 'var(--bg-secondary, rgba(var(--color-text-base), 0.02))',
                }}
              >
                <Box sx={{ flex: 1, minWidth: 0 }}>
                  <Typography sx={{ fontSize: '0.85rem', color: 'var(--text-primary)' }}>
                    {m.content || m.name}
                  </Typography>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 0.5 }}>
                    <Chip
                      label={m.sector || 'semantic'}
                      size="small"
                      sx={{ height: 18, fontSize: '0.62rem', bgcolor: '#10b981', color: '#fff' }}
                    />
                    {m.created_at && (
                      <Typography sx={{ fontSize: '0.66rem', color: 'var(--text-secondary)' }}>
                        {fmt(m.created_at)}
                      </Typography>
                    )}
                  </Box>
                </Box>
                <Tooltip title="Delete memory">
                  <span>
                    <IconButton
                      size="small"
                      disabled={busyLaui === m.laui}
                      onClick={() => void remove(m)}
                      sx={{ color: '#dc2626' }}
                    >
                      {busyLaui === m.laui ? (
                        <CircularProgress size={14} />
                      ) : (
                        <DeleteOutlineIcon sx={{ fontSize: 18 }} />
                      )}
                    </IconButton>
                  </span>
                </Tooltip>
              </Box>
            ))
          )}
        </Box>
      </Box>
    </Drawer>
  );
}
