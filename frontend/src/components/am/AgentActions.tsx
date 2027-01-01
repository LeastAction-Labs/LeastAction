/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useMemo, useState } from 'react';

import ArrowBackIosNewIcon from '@mui/icons-material/ArrowBackIosNew';
import ArticleOutlinedIcon from '@mui/icons-material/ArticleOutlined';
import BoltOutlinedIcon from '@mui/icons-material/BoltOutlined';
import GitHubIcon from '@mui/icons-material/GitHub';
import LaunchOutlinedIcon from '@mui/icons-material/LaunchOutlined';
import SearchIcon from '@mui/icons-material/Search';
import SmartToyOutlinedIcon from '@mui/icons-material/SmartToyOutlined';
import { Box, CircularProgress, InputBase, Tab, Tabs, Typography } from '@mui/material';

import type { AgentItem } from '@/screens/AgentExplorer';
import { approveAgentAction, rejectAgentAction } from '@/services/am.service';
import { searchCatalogItems } from '@/services/catalog.service';

import { SCROLL_BRAND } from './scrollFeedShared';

export interface AgentActionItem {
  laui: string;
  name: string;
  service?: string;
  summary?: string;
  note?: string;
  status?: string;
  agent_task_laui?: string;
  agent_name?: string;
  source_wiki_laui?: string;
  thread_laui?: string;
  external_url?: string;
  tool_name?: string;
  call_args?: string;
  created_at?: number | string;
  finished_at?: number | string;
}

const PROJECTION = [
  'name',
  'service',
  'summary',
  'note',
  'status',
  'agent_task_laui',
  'agent_name',
  'source_wiki_laui',
  'thread_laui',
  'external_url',
  'tool_name',
  'call_args',
  'created_at',
  'finished_at',
];

const SERVICE_COLOR: Record<string, string> = {
  GitHub: '#8957e5',
  Jira: '#2684ff',
  Gmail: '#ea4335',
  Email: '#ea4335',
  Outlook: '#0364b8',
  'Google Drive': '#1fa463',
  OneDrive: '#0364b8',
  Slack: '#e01e5a',
  Notion: '#9b9a97',
  Confluence: '#2684ff',
  Linear: '#5e6ad2',
};

function serviceColor(service?: string): string {
  return (service && SERVICE_COLOR[service]) || SCROLL_BRAND;
}

const STATUS_COLOR: Record<string, string> = {
  pending_approval: '#f59e0b',
  executing: '#3b82f6',
  done: '#10b981',
  failed: '#ef4444',
  skipped: '#9ca3af',
  rejected: '#9ca3af',
};

type ActionTab = 'pending' | 'executing' | 'done' | 'stats';

function unwrap(items: unknown[]): AgentActionItem[] {
  return (items || []).map((it) => {
    const rec = it as Record<string, unknown>;
    return (rec && rec.item ? rec.item : rec) as AgentActionItem;
  });
}

function relTime(v?: number | string): string {
  if (v == null || v === '') return '';
  let secs: number;
  if (typeof v === 'number') secs = v > 1e12 ? v / 1000 : v;
  else {
    const p = Date.parse(v);
    if (Number.isNaN(p)) return '';
    secs = p / 1000;
  }
  const d = Date.now() / 1000 - secs;
  if (!Number.isFinite(d) || d < 60) return 'now';
  if (d < 3600) return `${Math.floor(d / 60)}m ago`;
  if (d < 86400) return `${Math.floor(d / 3600)}h ago`;
  return `${Math.floor(d / 86400)}d ago`;
}

export interface ActionCounts {
  pending: number;
  executing: number;
  done: number;
  failed: number;
  total: number;
}

export function useAgentActions(agents: AgentItem[], selectedAgentLaui?: string) {
  const [actions, setActions] = useState<AgentActionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [nonce, setNonce] = useState(0);

  const agentLauis = useMemo(() => new Set(agents.map((a) => a.laui)), [agents]);
  const refresh = () => setNonce((n) => n + 1);

  useEffect(() => {
    let stop = false;
    const load = async () => {
      try {
        const res = await searchCatalogItems('agent_action', false, {
          perPage: 300,
          projection: PROJECTION,
          sortBy: 'created_at',
          sortOrder: 'desc',
        });
        if (stop) return;
        const all = unwrap(res?.items ?? []);
        const scoped = all
          .filter((a) => {
            if (selectedAgentLaui) return a.agent_task_laui === selectedAgentLaui;
            return a.agent_task_laui != null && agentLauis.has(a.agent_task_laui);
          })
          .sort((a, b) => tsOf(b.created_at) - tsOf(a.created_at));
        setActions(scoped);
      } catch {
        if (!stop) setActions([]);
      } finally {
        if (!stop) setLoading(false);
      }
    };
    void load();
    const id = setInterval(() => void load(), 10000);
    return () => {
      stop = true;
      clearInterval(id);
    };
  }, [agentLauis, selectedAgentLaui, nonce]);

  const pending = useMemo(() => actions.filter((a) => a.status === 'pending_approval'), [actions]);

  const counts = useMemo<ActionCounts>(() => {
    let pendingN = 0;
    let executing = 0;
    let done = 0;
    let failed = 0;
    for (const a of actions) {
      if (a.status === 'pending_approval') pendingN += 1;
      else if (a.status === 'executing') executing += 1;
      else if (a.status === 'failed') failed += 1;
      else if (a.status !== 'rejected') done += 1;
    }
    return { pending: pendingN, executing, done, failed, total: actions.length };
  }, [actions]);

  return { actions, pending, loading, counts, refresh };
}

export function useThreadPendingActions(threadId?: string) {
  const [pending, setPending] = useState<AgentActionItem[]>([]);
  const [nonce, setNonce] = useState(0);
  const refresh = () => setNonce((n) => n + 1);

  useEffect(() => {
    if (!threadId) {
      setPending([]);
      return;
    }
    let stop = false;
    const load = async () => {
      try {
        const res = await searchCatalogItems('agent_action', false, {
          perPage: 100,
          projection: PROJECTION,
          sortBy: 'created_at',
          sortOrder: 'desc',
          filters: { thread_laui: threadId },
        });
        if (stop) return;
        setPending(unwrap(res?.items ?? []).filter((a) => a.status === 'pending_approval'));
      } catch {
        if (!stop) setPending([]);
      }
    };
    void load();
    const id = setInterval(() => void load(), 8000);
    return () => {
      stop = true;
      clearInterval(id);
    };
  }, [threadId, nonce]);

  return { pending, refresh };
}

function tsOf(v?: number | string): number {
  if (typeof v === 'number') return v > 1e12 ? v / 1000 : v;
  if (typeof v === 'string') {
    const p = Date.parse(v);
    return Number.isNaN(p) ? 0 : p / 1000;
  }
  return 0;
}

export function AgentActionsSidebar({
  agents,
  selectedAgentLaui,
  onOpen,
  active,
}: {
  agents: AgentItem[];
  selectedAgentLaui?: string;
  onOpen: () => void;
  active?: boolean;
}) {
  const { actions, pending, loading, counts, refresh } = useAgentActions(agents, selectedAgentLaui);
  const recent = actions.filter((a) => a.status !== 'pending_approval').slice(0, 5);

  return (
    <Box
      sx={{
        borderTop: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
        display: 'flex',
        flexDirection: 'column',
        maxHeight: 320,
        flexShrink: 0,
      }}
    >
      <Box
        onClick={onOpen}
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 0.75,
          px: 2,
          py: 1,
          cursor: 'pointer',
          borderLeft: active ? `3px solid ${SCROLL_BRAND}` : '3px solid transparent',
          bgcolor: active ? 'var(--bg-selected)' : 'transparent',
          '&:hover': { bgcolor: active ? 'var(--bg-selected)' : 'var(--bg-tertiary)' },
        }}
      >
        <BoltOutlinedIcon sx={{ fontSize: 15, color: SCROLL_BRAND }} />
        <Typography
          sx={{
            fontSize: '0.7rem',
            fontWeight: 700,
            color: 'var(--text-secondary)',
            textTransform: 'uppercase',
            letterSpacing: '0.06em',
            flex: 1,
          }}
        >
          Agent actions
        </Typography>
        <Box sx={{ display: 'flex', gap: 0.5 }}>
          {counts.pending > 0 && (
            <MiniCount value={counts.pending} color={STATUS_COLOR.pending_approval} />
          )}
          <MiniCount value={counts.executing} color={STATUS_COLOR.executing} />
          <MiniCount value={counts.done} color={STATUS_COLOR.done} />
          <MiniCount value={counts.failed} color={STATUS_COLOR.failed} />
        </Box>
      </Box>

      {pending.length > 0 && (
        <Box sx={{ px: 1, pb: 0.5 }}>
          <Typography
            sx={{
              px: 1,
              py: 0.5,
              fontSize: '0.62rem',
              fontWeight: 800,
              color: STATUS_COLOR.pending_approval,
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
            }}
          >
            Needs your approval · {pending.length}
          </Typography>
          {pending.map((a) => (
            <PendingActionCard key={a.laui} action={a} onResolved={() => refresh()} compact />
          ))}
        </Box>
      )}

      <Box sx={{ overflow: 'auto', px: 1, pb: 1 }}>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 2 }}>
            <CircularProgress size={16} />
          </Box>
        ) : recent.length === 0 ? (
          <Typography sx={{ px: 1, py: 1, fontSize: '0.72rem', color: 'var(--text-dim, #9ca3af)' }}>
            No actions yet — they appear here as agents use their tools.
          </Typography>
        ) : (
          recent.map((a) => (
            <Box
              key={a.laui}
              onClick={onOpen}
              sx={{
                display: 'flex',
                alignItems: 'flex-start',
                gap: 0.75,
                px: 1,
                py: 0.6,
                borderRadius: 1,
                cursor: 'pointer',
                '&:hover': { bgcolor: 'var(--bg-tertiary)' },
              }}
            >
              <Box
                sx={{
                  mt: 0.5,
                  width: 7,
                  height: 7,
                  borderRadius: '50%',
                  flexShrink: 0,
                  bgcolor: STATUS_COLOR[a.status ?? 'done'] ?? STATUS_COLOR.done,
                }}
              />
              <Box sx={{ minWidth: 0, flex: 1 }}>
                <Typography
                  sx={{ fontSize: '0.76rem', fontWeight: 600, color: 'var(--text-primary)' }}
                  noWrap
                >
                  {a.summary || a.service || 'Action'}
                </Typography>
                <Typography sx={{ fontSize: '0.68rem', color: 'var(--text-secondary)' }} noWrap>
                  {a.service || ''}
                  {a.service && a.created_at ? ' · ' : ''}
                  {relTime(a.created_at)}
                </Typography>
              </Box>
            </Box>
          ))
        )}
      </Box>
    </Box>
  );
}

function MiniCount({ value, color }: { value: number; color: string }) {
  return (
    <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.3 }}>
      <Box sx={{ width: 6, height: 6, borderRadius: '50%', bgcolor: color }} />
      <Typography sx={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-secondary)' }}>
        {value}
      </Typography>
    </Box>
  );
}

interface Props {
  agents: AgentItem[];
  selectedAgentLaui?: string;
  onBack: () => void;
  onOpenCard?: (wikiLaui: string) => void;
}

export default function AgentActions({ agents, selectedAgentLaui, onBack, onOpenCard }: Props) {
  const { actions, pending, loading, counts, refresh } = useAgentActions(agents, selectedAgentLaui);
  const [tab, setTab] = useState<ActionTab>('done');
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const byTab = actions.filter((a) =>
      tab === 'executing'
        ? a.status === 'executing'
        : a.status !== 'executing' && a.status !== 'pending_approval',
    );
    if (!q) return byTab;
    return byTab.filter((a) =>
      [a.tool_name, a.agent_name, a.summary, a.name].some((f) =>
        (f || '').toLowerCase().includes(q),
      ),
    );
  }, [actions, tab, query]);

  return (
    <Box
      sx={{
        flex: 1,
        minHeight: 0,
        display: 'flex',
        flexDirection: 'column',
        bgcolor: 'var(--bg-primary)',
      }}
    >
      <Box sx={{ px: 3, pt: 2, pb: 1 }}>
        <Box
          onClick={onBack}
          sx={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 0.5,
            cursor: 'pointer',
            color: 'var(--text-secondary)',
            mb: 1,
            '&:hover': { color: SCROLL_BRAND },
          }}
        >
          <ArrowBackIosNewIcon sx={{ fontSize: 11 }} />
          <Typography sx={{ fontSize: '0.78rem', fontWeight: 600 }}>Inbox</Typography>
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <BoltOutlinedIcon sx={{ fontSize: 22, color: SCROLL_BRAND }} />
          <Typography sx={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--text-primary)' }}>
            Agent actions
          </Typography>
          <Box
            sx={{
              px: 1,
              py: 0.1,
              borderRadius: 1,
              bgcolor: 'var(--bg-tertiary)',
              fontSize: '0.8rem',
              fontWeight: 700,
              color: 'var(--text-secondary)',
            }}
          >
            {counts.total}
          </Box>
        </Box>

        <Box sx={{ display: 'flex', gap: 1, mt: 1.5 }}>
          <SummaryChip
            label="pending"
            value={counts.pending}
            color={STATUS_COLOR.pending_approval}
          />
          <SummaryChip label="executing" value={counts.executing} color={STATUS_COLOR.executing} />
          <SummaryChip label="done" value={counts.done} color={STATUS_COLOR.done} />
          <SummaryChip label="failed" value={counts.failed} color={STATUS_COLOR.failed} />
        </Box>

        <Box
          sx={{
            mt: 1.5,
            display: 'flex',
            alignItems: 'center',
            gap: 1,
            px: 1.5,
            py: 0.6,
            borderRadius: 2,
            bgcolor: 'var(--bg-secondary, #fafafa)',
            border: '1px solid var(--border-color, rgba(var(--color-text-base), 0.12))',
            maxWidth: 520,
            '&:focus-within': { borderColor: SCROLL_BRAND },
          }}
        >
          <SearchIcon sx={{ fontSize: 18, color: 'var(--text-dim, #9ca3af)' }} />
          <InputBase
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search actions…"
            sx={{ flex: 1, fontSize: '0.85rem', color: 'var(--text-primary)' }}
          />
        </Box>

        <Tabs
          value={tab}
          onChange={(_, v) => setTab(v)}
          sx={{
            mt: 1,
            minHeight: 38,
            borderBottom: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
            '& .MuiTab-root': {
              minHeight: 38,
              textTransform: 'none',
              fontSize: '0.85rem',
              fontWeight: 600,
              color: 'var(--text-secondary)',
              px: 1.5,
              minWidth: 0,
            },
            '& .Mui-selected': { color: `${SCROLL_BRAND} !important` },
            '& .MuiTabs-indicator': { backgroundColor: SCROLL_BRAND, height: 2 },
          }}
        >
          <Tab value="pending" label={`Pending${counts.pending ? ` · ${counts.pending}` : ''}`} />
          <Tab
            value="executing"
            label={`Executing${counts.executing ? ` · ${counts.executing}` : ''}`}
          />
          <Tab value="done" label="Done" />
          <Tab value="stats" label="Stats" />
        </Tabs>
      </Box>

      <Box sx={{ flex: 1, overflow: 'auto', px: 3, pb: 3, pt: 1.5 }}>
        <Box sx={{ maxWidth: 900, mx: 'auto' }}>
          {loading ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', mt: 6 }}>
              <CircularProgress size={22} />
            </Box>
          ) : tab === 'stats' ? (
            <StatsView actions={actions} />
          ) : tab === 'pending' ? (
            pending.length === 0 ? (
              <Box sx={{ textAlign: 'center', mt: 7, color: 'var(--text-secondary)' }}>
                <BoltOutlinedIcon sx={{ fontSize: 34, opacity: 0.3 }} />
                <Typography sx={{ mt: 1, fontSize: '0.85rem' }}>
                  Nothing awaiting approval. Actions queue here when an agent set to require
                  approval wants to touch an external service.
                </Typography>
              </Box>
            ) : (
              pending.map((a) => (
                <PendingActionCard key={a.laui} action={a} onResolved={() => refresh()} />
              ))
            )
          ) : filtered.length === 0 ? (
            <Box sx={{ textAlign: 'center', mt: 7, color: 'var(--text-secondary)' }}>
              <BoltOutlinedIcon sx={{ fontSize: 34, opacity: 0.3 }} />
              <Typography sx={{ mt: 1, fontSize: '0.85rem' }}>
                {tab === 'executing'
                  ? 'Nothing running right now — actions appear here as agents use their tools.'
                  : 'No completed actions yet.'}
              </Typography>
            </Box>
          ) : (
            filtered.map((a) => <ActionRow key={a.laui} action={a} onOpenCard={onOpenCard} />)
          )}
        </Box>
      </Box>
    </Box>
  );
}

function SummaryChip({ label, value, color }: { label: string; value: number; color: string }) {
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: 0.6,
        px: 1,
        py: 0.35,
        borderRadius: 5,
        bgcolor: 'var(--bg-tertiary)',
      }}
    >
      <Box sx={{ width: 7, height: 7, borderRadius: '50%', bgcolor: color }} />
      <Typography sx={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--text-primary)' }}>
        {value}
      </Typography>
      <Typography sx={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>{label}</Typography>
    </Box>
  );
}

function ActionRow({
  action,
  onOpenCard,
}: {
  action: AgentActionItem;
  onOpenCard?: (wikiLaui: string) => void;
}) {
  const color = STATUS_COLOR[action.status ?? 'done'] ?? STATUS_COLOR.done;
  const svcColor = serviceColor(action.service);
  return (
    <Box
      sx={{
        display: 'flex',
        gap: 1.25,
        p: 1.5,
        mb: 1,
        borderRadius: 2,
        border: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
        bgcolor: 'var(--bg-secondary, #fafafa)',
        transition: 'border-color 0.15s, box-shadow 0.15s',
        '&:hover': { borderColor: svcColor, boxShadow: `0 1px 8px ${svcColor}22` },
      }}
    >
      <ServiceBadge service={action.service} color={svcColor} />
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
          <Typography
            sx={{ fontSize: '0.9rem', fontWeight: 700, color: 'var(--text-primary)' }}
            noWrap
          >
            {action.summary || action.service || 'Action'}
          </Typography>
          <StatusPill status={action.status} color={color} />
          <Box sx={{ flex: 1 }} />
          <Typography
            sx={{ fontSize: '0.72rem', color: 'var(--text-dim, #9ca3af)', flexShrink: 0 }}
          >
            {relTime(action.created_at)}
          </Typography>
        </Box>
        {action.service && (
          <Typography sx={{ fontSize: '0.74rem', fontWeight: 600, color: svcColor, mt: 0.15 }}>
            {action.service}
          </Typography>
        )}
        {action.note && (
          <Typography
            sx={{
              fontSize: '0.78rem',
              color: 'var(--text-secondary)',
              mt: 0.6,
              lineHeight: 1.5,
              fontStyle: 'italic',
              display: '-webkit-box',
              WebkitLineClamp: 2,
              WebkitBoxOrient: 'vertical',
              overflow: 'hidden',
            }}
          >
            {action.note}
          </Typography>
        )}
        <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 0.75, mt: 1 }}>
          {action.agent_name && (
            <Chip icon={<SmartToyOutlinedIcon sx={{ fontSize: 13 }} />} text={action.agent_name} />
          )}
          {action.source_wiki_laui && (
            <Chip
              icon={<ArticleOutlinedIcon sx={{ fontSize: 13 }} />}
              text="Inbox item"
              onClick={onOpenCard ? () => onOpenCard(action.source_wiki_laui!) : undefined}
              accent
            />
          )}
          {action.external_url && (
            <Chip
              icon={<LaunchOutlinedIcon sx={{ fontSize: 13 }} />}
              text="Open artifact"
              href={action.external_url}
              accent
            />
          )}
        </Box>
      </Box>
    </Box>
  );
}

export function PendingActionCard({
  action,
  onResolved,
  compact,
}: {
  action: AgentActionItem;
  onResolved?: (laui: string) => void;
  compact?: boolean;
}) {
  const [busy, setBusy] = useState<'approve' | 'reject' | null>(null);
  const svcColor = serviceColor(action.service);

  const decide = async (kind: 'approve' | 'reject') => {
    setBusy(kind);
    try {
      if (kind === 'approve') await approveAgentAction(action.laui);
      else await rejectAgentAction(action.laui);
      onResolved?.(action.laui);
    } catch {
      setBusy(null);
    }
  };

  return (
    <Box
      sx={{
        display: 'flex',
        gap: 1,
        p: compact ? 1 : 1.5,
        mb: 1,
        borderRadius: 2,
        border: `1px solid ${svcColor}44`,
        bgcolor: 'var(--bg-secondary, #fafafa)',
      }}
    >
      <ServiceBadge service={action.service} color={svcColor} />
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
          <Typography
            sx={{
              fontSize: compact ? '0.8rem' : '0.9rem',
              fontWeight: 700,
              color: 'var(--text-primary)',
              flex: 1,
            }}
          >
            {action.summary || action.tool_name || 'Action'}
          </Typography>
          {action.service && (
            <Box
              sx={{
                flexShrink: 0,
                px: 0.75,
                py: 0.1,
                borderRadius: 5,
                bgcolor: `${svcColor}22`,
                color: svcColor,
                fontSize: '0.66rem',
                fontWeight: 700,
              }}
            >
              {action.service}
            </Box>
          )}
        </Box>
        {action.note && (
          <Typography
            sx={{
              fontSize: '0.74rem',
              color: 'var(--text-secondary)',
              mt: 0.4,
              lineHeight: 1.45,
              fontStyle: 'italic',
              display: '-webkit-box',
              WebkitLineClamp: 3,
              WebkitBoxOrient: 'vertical',
              overflow: 'hidden',
            }}
          >
            {action.note}
          </Typography>
        )}
        <Box sx={{ display: 'flex', gap: 0.75, mt: 1 }}>
          <Box
            component="button"
            disabled={!!busy}
            onClick={() => void decide('approve')}
            sx={{
              border: 'none',
              cursor: busy ? 'default' : 'pointer',
              px: 1.5,
              py: 0.45,
              borderRadius: 1.5,
              bgcolor: 'var(--text-primary)',
              color: 'var(--bg-secondary)',
              fontSize: '0.74rem',
              fontWeight: 700,
              opacity: busy ? 0.6 : 1,
              '&:hover': { bgcolor: '#c2410c' },
            }}
          >
            {busy === 'approve' ? 'Approving…' : 'Approve'}
          </Box>
          <Box
            component="button"
            disabled={!!busy}
            onClick={() => void decide('reject')}
            sx={{
              cursor: busy ? 'default' : 'pointer',
              px: 1.5,
              py: 0.45,
              borderRadius: 1.5,
              bgcolor: 'transparent',
              border: '1px solid var(--border-color, rgba(var(--color-text-base), 0.2))',
              color: 'var(--text-secondary)',
              fontSize: '0.74rem',
              fontWeight: 700,
              opacity: busy ? 0.6 : 1,
              '&:hover': { bgcolor: 'var(--bg-tertiary)' },
            }}
          >
            {busy === 'reject' ? 'Declining…' : 'Decline'}
          </Box>
        </Box>
      </Box>
    </Box>
  );
}

function ServiceBadge({ service, color }: { service?: string; color: string }) {
  return (
    <Box
      sx={{
        width: 30,
        height: 30,
        borderRadius: 1.5,
        flexShrink: 0,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        bgcolor: `${color}22`,
        color,
      }}
    >
      {service === 'GitHub' ? (
        <GitHubIcon sx={{ fontSize: 18 }} />
      ) : (
        <Typography sx={{ fontSize: '0.85rem', fontWeight: 800, color }}>
          {(service || '?').charAt(0).toUpperCase()}
        </Typography>
      )}
    </Box>
  );
}

function StatusPill({ status, color }: { status?: string; color: string }) {
  const label = status || 'done';
  return (
    <Box
      sx={{
        px: 0.75,
        py: 0.1,
        borderRadius: 5,
        bgcolor: `${color}22`,
        color,
        fontSize: '0.66rem',
        fontWeight: 700,
        textTransform: 'uppercase',
        letterSpacing: '0.04em',
      }}
    >
      {label}
    </Box>
  );
}

function Chip({
  icon,
  text,
  onClick,
  href,
  accent,
}: {
  icon: React.ReactNode;
  text: string;
  onClick?: () => void;
  href?: string;
  accent?: boolean;
}) {
  const clickable = Boolean(onClick || href);
  return (
    <Box
      component={href ? 'a' : 'div'}
      href={href}
      target={href ? '_blank' : undefined}
      rel={href ? 'noreferrer' : undefined}
      onClick={onClick}
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 0.4,
        px: 0.85,
        py: 0.3,
        borderRadius: 5,
        bgcolor: 'var(--bg-tertiary)',
        color: accent ? SCROLL_BRAND : 'var(--text-secondary)',
        fontSize: '0.72rem',
        fontWeight: 600,
        textDecoration: 'none',
        cursor: clickable ? 'pointer' : 'default',
        '&:hover': clickable ? { bgcolor: 'var(--bg-selected)' } : undefined,
      }}
    >
      {icon}
      <Typography component="span" sx={{ fontSize: '0.72rem', fontWeight: 600 }} noWrap>
        {text}
      </Typography>
    </Box>
  );
}

function StatsView({ actions }: { actions: AgentActionItem[] }) {
  const byService = useMemo(() => tally(actions, (a) => a.service || 'unknown'), [actions]);
  const byAgent = useMemo(() => tally(actions, (a) => a.agent_name || 'unknown'), [actions]);
  return (
    <Box sx={{ display: 'flex', gap: 4, flexWrap: 'wrap', mt: 1 }}>
      <StatTable title="By service" rows={byService} />
      <StatTable title="By agent" rows={byAgent} />
    </Box>
  );
}

function tally(
  actions: AgentActionItem[],
  key: (a: AgentActionItem) => string,
): [string, number][] {
  const m = new Map<string, number>();
  for (const a of actions) m.set(key(a), (m.get(key(a)) ?? 0) + 1);
  return [...m.entries()].sort((x, y) => y[1] - x[1]);
}

function StatTable({ title, rows }: { title: string; rows: [string, number][] }) {
  const max = rows.reduce((m, [, v]) => Math.max(m, v), 0) || 1;
  return (
    <Box
      sx={{
        flex: 1,
        minWidth: 260,
        p: 2,
        borderRadius: 2,
        border: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
        bgcolor: 'var(--bg-secondary, #fafafa)',
      }}
    >
      <Typography
        sx={{
          fontSize: '0.72rem',
          fontWeight: 700,
          textTransform: 'uppercase',
          letterSpacing: '0.06em',
          color: 'var(--text-secondary)',
          mb: 1.25,
        }}
      >
        {title}
      </Typography>
      {rows.length === 0 ? (
        <Typography sx={{ fontSize: '0.8rem', color: 'var(--text-dim, #9ca3af)' }}>
          No data.
        </Typography>
      ) : (
        rows.map(([k, v]) => (
          <Box key={k} sx={{ mb: 1 }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.4 }}>
              <Typography
                sx={{
                  fontSize: '0.8rem',
                  color: 'var(--text-primary)',
                  fontFamily: 'var(--font-mono)',
                }}
                noWrap
              >
                {k}
              </Typography>
              <Typography
                sx={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--text-secondary)' }}
              >
                {v}
              </Typography>
            </Box>
            <Box
              sx={{ height: 4, borderRadius: 2, bgcolor: 'var(--bg-tertiary)', overflow: 'hidden' }}
            >
              <Box
                sx={{
                  height: '100%',
                  width: `${(v / max) * 100}%`,
                  bgcolor: SCROLL_BRAND,
                  borderRadius: 2,
                }}
              />
            </Box>
          </Box>
        ))
      )}
    </Box>
  );
}
