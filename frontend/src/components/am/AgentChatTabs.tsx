/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import AddIcon from '@mui/icons-material/Add';
import CloseIcon from '@mui/icons-material/Close';
import HistoryOutlinedIcon from '@mui/icons-material/HistoryOutlined';
import {
  Box,
  Button,
  IconButton,
  Menu,
  MenuItem,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';

import {
  type ThreadState,
  type ThreadSummary,
  deleteThread,
  listThreads,
  renameThread,
} from '@/services/am.service';

import AgentChatSurface, { type ChatStarter, STATE_COLOR } from './AgentChatSurface';

interface Tab {
  key: string; // stable id (threadId once it exists, else a temp id)
  threadId?: string;
  label: string;
  state?: ThreadState;
}

interface Props {
  agentTaskLaui: string;
  agentName?: string;
  initialThreadId?: string;
  onActiveThread?: (threadId: string | undefined) => void;
  /** Bumped by the sidebar's "New chat" to open a fresh tab here. A counter,
   *  not a boolean, so consecutive clicks each register. */
  newChatSignal?: number;
  /** Shown on a fresh chat instead of the bare placeholder. */
  starter?: ChatStarter;
  /** Offer the composer's upload / reference-document affordance. */
  attachments?: boolean;
  /** Required when `attachments` is set. */
  teamLaui?: string;
}

const rid = () => Math.random().toString(36).slice(2, 10);
const labelFromPrompt = (p: string) => {
  const words = p.trim().split(/\s+/);
  return words.slice(0, 6).join(' ') + (words.length > 6 ? '…' : '');
};

/**
 * Multi-tab chat (frontend design §3.3.2): one tab per thread/matter, switchable,
 * persisted across refreshes (localStorage + the active thread in the URL). The
 * tab strip owns new-chat, close, and reopening a past thread; each active tab
 * renders one AgentChatSurface.
 */
export default function AgentChatTabs({
  agentTaskLaui,
  agentName,
  initialThreadId,
  onActiveThread,
  newChatSignal = 0,
  starter,
  attachments,
  teamLaui,
}: Props) {
  const [tabs, setTabs] = useState<Tab[]>([]);
  const [activeKey, setActiveKey] = useState<string>('');
  const [historyAnchor, setHistoryAnchor] = useState<HTMLElement | null>(null);
  const [history, setHistory] = useState<ThreadSummary[]>([]);
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [editValue, setEditValue] = useState('');
  const [ctx, setCtx] = useState<{ mouseX: number; mouseY: number; key: string } | null>(null);

  const storageKey = `am:tabs:${agentTaskLaui}`;

  // Initialise tabs from localStorage + the URL thread, then enrich from server.
  useEffect(() => {
    let saved: Tab[] = [];
    try {
      saved = (JSON.parse(localStorage.getItem(storageKey) || '[]') as Tab[]).map((s) => ({
        key: s.threadId ?? rid(),
        threadId: s.threadId,
        label: s.label,
        state: s.state,
      }));
    } catch {
      saved = [];
    }
    let next = saved;
    if (initialThreadId && !next.some((t) => t.threadId === initialThreadId)) {
      next = [
        {
          key: initialThreadId,
          threadId: initialThreadId,
          label: `Chat ${initialThreadId.slice(0, 8)}`,
        },
        ...next,
      ];
    }
    if (next.length === 0) next = [{ key: rid(), label: 'New chat' }];
    setTabs(next);
    setActiveKey(initialThreadId ?? next[0].key);

    void listThreads(agentTaskLaui)
      .then((summaries) => {
        setTabs((prev) =>
          prev.map((t) => {
            const s = summaries.find((x) => x.laui === t.threadId);
            if (!s) return t;
            const label = t.label.startsWith('Chat ') && s.title ? s.title : t.label;
            return { ...t, label, state: s.state };
          }),
        );
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentTaskLaui]);

  // Resume a session picked outside this strip (the sidebar's session list):
  // open it as a tab if it isn't one already, then focus it. Without this the
  // prop only mattered on mount, so clicking a past session did nothing.
  useEffect(() => {
    if (!initialThreadId || !tabs.length) return;
    const existing = tabs.find((t) => t.threadId === initialThreadId);
    if (existing) {
      if (existing.key !== activeKey) setActiveKey(existing.key);
      return;
    }
    setTabs((prev) =>
      prev.some((t) => t.threadId === initialThreadId)
        ? prev
        : [
            ...prev,
            {
              key: initialThreadId,
              threadId: initialThreadId,
              label: `Chat ${initialThreadId.slice(0, 8)}`,
            },
          ],
    );
    setActiveKey(initialThreadId);
    // Give the new tab its real title.
    void listThreads(agentTaskLaui)
      .then((summaries) => {
        const s = summaries.find((x) => x.laui === initialThreadId);
        if (s?.title) {
          setTabs((prev) =>
            prev.map((t) =>
              t.threadId === initialThreadId ? { ...t, label: s.title!, state: s.state } : t,
            ),
          );
        }
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialThreadId]);

  // "New chat" from the sidebar. Clearing the URL's thread param alone does
  // nothing here (the resume effect ignores undefined), so this is the signal
  // that actually opens a fresh tab. Skips the initial render.
  const newChatSeen = useRef(newChatSignal);
  useEffect(() => {
    if (newChatSignal === newChatSeen.current) return;
    newChatSeen.current = newChatSignal;
    // Already sitting on an unsent blank chat? Just focus it.
    const blank = tabs.find((t) => !t.threadId);
    if (blank) {
      setActiveKey(blank.key);
      return;
    }
    const key = rid();
    setTabs((prev) => [...prev, { key, label: 'New chat' }]);
    setActiveKey(key);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [newChatSignal]);

  // Persist tabs that have a thread (skip an unsent "New chat").
  useEffect(() => {
    const persistable = tabs
      .filter((t) => t.threadId)
      .map((t) => ({ threadId: t.threadId, label: t.label, state: t.state }));
    try {
      localStorage.setItem(storageKey, JSON.stringify(persistable));
    } catch {
      /* ignore quota */
    }
  }, [tabs, storageKey]);

  const activeTab = useMemo(
    () => tabs.find((t) => t.key === activeKey) ?? tabs[0],
    [tabs, activeKey],
  );

  const selectTab = useCallback(
    (tab: Tab) => {
      setActiveKey(tab.key);
      onActiveThread?.(tab.threadId);
    },
    [onActiveThread],
  );

  const newTab = useCallback(() => {
    const key = rid();
    setTabs((prev) => [...prev, { key, label: 'New chat' }]);
    setActiveKey(key);
    onActiveThread?.(undefined);
  }, [onActiveThread]);

  const closeTab = useCallback(
    (key: string) => {
      setTabs((prev) => {
        const idx = prev.findIndex((t) => t.key === key);
        const next = prev.filter((t) => t.key !== key);
        const ensured = next.length ? next : [{ key: rid(), label: 'New chat' }];
        if (key === activeKey) {
          const fallback = ensured[Math.max(0, idx - 1)] ?? ensured[0];
          setActiveKey(fallback.key);
          onActiveThread?.(fallback.threadId);
        }
        return ensured;
      });
    },
    [activeKey, onActiveThread],
  );

  const handleThread = useCallback(
    (key: string, threadId: string, firstPrompt?: string) => {
      setTabs((prev) =>
        prev.map((t) =>
          t.key === key
            ? {
                ...t,
                threadId,
                label:
                  t.label === 'New chat' && firstPrompt ? labelFromPrompt(firstPrompt) : t.label,
              }
            : t,
        ),
      );
      onActiveThread?.(threadId);
    },
    [onActiveThread],
  );

  const handleState = useCallback((key: string, state: ThreadState | undefined) => {
    setTabs((prev) => prev.map((t) => (t.key === key ? { ...t, state } : t)));
  }, []);

  const openHistory = useCallback(
    async (e: React.MouseEvent<HTMLElement>) => {
      setHistoryAnchor(e.currentTarget);
      try {
        setHistory(await listThreads(agentTaskLaui));
      } catch {
        setHistory([]);
      }
    },
    [agentTaskLaui],
  );

  const openPast = useCallback(
    (s: ThreadSummary) => {
      setHistoryAnchor(null);
      const existing = tabs.find((t) => t.threadId === s.laui);
      if (existing) {
        selectTab(existing);
        return;
      }
      const tab: Tab = {
        key: s.laui,
        threadId: s.laui,
        label: s.title || `Chat ${s.laui.slice(0, 8)}`,
        state: s.state,
      };
      setTabs((prev) => [...prev, tab]);
      setActiveKey(tab.key);
      onActiveThread?.(tab.threadId);
    },
    [tabs, selectTab, onActiveThread],
  );

  const startRename = useCallback((tab: Tab) => {
    setCtx(null);
    setEditingKey(tab.key);
    setEditValue(tab.label);
  }, []);

  const commitRename = useCallback(() => {
    const key = editingKey;
    const name = editValue.trim();
    setEditingKey(null);
    if (!key || !name) return;
    const tab = tabs.find((t) => t.key === key);
    setTabs((prev) => prev.map((t) => (t.key === key ? { ...t, label: name } : t)));
    if (tab?.threadId) void renameThread(tab.threadId, name).catch(() => {});
  }, [editingKey, editValue, tabs]);

  const handleDelete = useCallback(
    (tab: Tab) => {
      setCtx(null);
      if (tab.threadId) {
        void deleteThread(tab.threadId).catch(() => {});
        setHistory((prev) => prev.filter((h) => h.laui !== tab.threadId));
      }
      closeTab(tab.key);
    },
    [closeTab],
  );

  if (!activeTab) return null;

  return (
    <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
      {/* Tab strip */}
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 0.5,
          px: 1,
          py: 0.5,
          borderBottom: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
          overflowX: 'auto',
        }}
      >
        {tabs.map((t) => {
          const active = t.key === activeKey;
          return (
            <Box
              key={t.key}
              onClick={() => selectTab(t)}
              onContextMenu={(e) => {
                e.preventDefault();
                setCtx({ mouseX: e.clientX, mouseY: e.clientY, key: t.key });
              }}
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 0.75,
                px: 1.25,
                py: 0.5,
                borderRadius: 1.5,
                cursor: 'pointer',
                flexShrink: 0,
                maxWidth: 200,
                bgcolor: active ? 'var(--accent-soft, rgba(124,58,237,0.12))' : 'transparent',
                '&:hover': {
                  bgcolor: active
                    ? undefined
                    : 'var(--bg-hover, rgba(var(--color-text-base), 0.04))',
                },
              }}
            >
              <Box
                sx={{
                  width: 7,
                  height: 7,
                  borderRadius: '50%',
                  flexShrink: 0,
                  bgcolor: t.state ? (STATE_COLOR[t.state] ?? '#9ca3af') : '#9ca3af',
                }}
              />
              {editingKey === t.key ? (
                <TextField
                  value={editValue}
                  autoFocus
                  variant="standard"
                  onChange={(e) => setEditValue(e.target.value)}
                  onClick={(e) => e.stopPropagation()}
                  onBlur={commitRename}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      commitRename();
                    } else if (e.key === 'Escape') {
                      setEditingKey(null);
                    }
                  }}
                  sx={{ '& .MuiInput-input': { fontSize: '0.8rem', py: 0, width: 130 } }}
                />
              ) : (
                <Typography
                  noWrap
                  onDoubleClick={(e) => {
                    e.stopPropagation();
                    startRename(t);
                  }}
                  sx={{
                    fontSize: '0.8rem',
                    fontWeight: active ? 600 : 400,
                    color: active ? 'var(--accent, #7c3aed)' : 'var(--text-primary)',
                  }}
                >
                  {t.label}
                </Typography>
              )}
              <CloseIcon
                onClick={(e) => {
                  e.stopPropagation();
                  closeTab(t.key);
                }}
                sx={{
                  fontSize: 14,
                  color: 'var(--text-secondary)',
                  '&:hover': { color: 'var(--text-primary)' },
                }}
              />
            </Box>
          );
        })}
        <Tooltip title="New chat">
          <IconButton size="small" onClick={newTab} sx={{ color: 'var(--text-secondary)' }}>
            <AddIcon sx={{ fontSize: 18 }} />
          </IconButton>
        </Tooltip>
        <Box sx={{ flex: 1 }} />
        {/* Labelled, not a bare icon: resuming an earlier matter is a primary
            action here, and an unlabelled clock hid it. */}
        <Button
          size="small"
          onClick={(e) => void openHistory(e)}
          startIcon={<HistoryOutlinedIcon sx={{ fontSize: 16 }} />}
          sx={{
            textTransform: 'none',
            fontSize: '0.78rem',
            color: 'var(--text-secondary)',
            flexShrink: 0,
            mr: 0.5,
          }}
        >
          Past chats
        </Button>
        <Menu
          anchorEl={historyAnchor}
          open={Boolean(historyAnchor)}
          onClose={() => setHistoryAnchor(null)}
          slotProps={{ paper: { sx: { maxHeight: 360, width: 320 } } }}
        >
          {history.length === 0 ? (
            <MenuItem disabled sx={{ fontSize: '0.8rem' }}>
              No past chats
            </MenuItem>
          ) : (
            history.map((h) => (
              <MenuItem key={h.laui} onClick={() => openPast(h)} sx={{ display: 'block', py: 1 }}>
                <Typography
                  noWrap
                  sx={{ fontSize: '0.82rem', fontWeight: 500, color: 'var(--text-primary)' }}
                >
                  {h.title || `Chat ${h.laui.slice(0, 8)}`}
                </Typography>
                <Typography sx={{ fontSize: '0.68rem', color: 'var(--text-secondary)' }}>
                  {h.state}
                  {h.updated_at ? ` · ${new Date(h.updated_at * 1000).toLocaleString()}` : ''}
                </Typography>
              </MenuItem>
            ))
          )}
        </Menu>
        <Menu
          open={Boolean(ctx)}
          onClose={() => setCtx(null)}
          anchorReference="anchorPosition"
          anchorPosition={ctx ? { top: ctx.mouseY, left: ctx.mouseX } : undefined}
        >
          <MenuItem
            onClick={() => {
              const t = tabs.find((x) => x.key === ctx?.key);
              if (t) startRename(t);
            }}
            sx={{ fontSize: '0.82rem' }}
          >
            Rename
          </MenuItem>
          <MenuItem
            onClick={() => {
              const t = tabs.find((x) => x.key === ctx?.key);
              if (t) handleDelete(t);
            }}
            sx={{ fontSize: '0.82rem', color: '#dc2626' }}
          >
            Delete chat
          </MenuItem>
        </Menu>
      </Box>

      {/* Active conversation */}
      <AgentChatSurface
        key={activeTab.key}
        agentTaskLaui={agentTaskLaui}
        agentName={agentName}
        initialThreadId={activeTab.threadId}
        onThread={(tid, fp) => handleThread(activeTab.key, tid, fp)}
        onState={(s) => handleState(activeTab.key, s)}
        starter={starter}
        attachments={attachments}
        teamLaui={teamLaui}
      />
    </Box>
  );
}
