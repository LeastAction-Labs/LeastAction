/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import ArticleOutlinedIcon from '@mui/icons-material/ArticleOutlined';
import EmailOutlinedIcon from '@mui/icons-material/EmailOutlined';
import EventOutlinedIcon from '@mui/icons-material/EventOutlined';
import RefreshIcon from '@mui/icons-material/Refresh';
import SearchIcon from '@mui/icons-material/Search';
import SmartToyOutlinedIcon from '@mui/icons-material/SmartToyOutlined';
import TagOutlinedIcon from '@mui/icons-material/Tag';
import {
  Box,
  Chip,
  CircularProgress,
  IconButton,
  InputBase,
  Tab,
  Tabs,
  Tooltip,
  Typography,
} from '@mui/material';

import { getThread } from '@/services/am.service';
import { getChildCatalogNodesByType, searchCatalogItems } from '@/services/catalog.service';

import DocWikiDetailPanel from './DocWikiDetailPanel';
import {
  DONE_STATUSES,
  type DocWikiCard,
  OPEN_STATUSES,
  SCROLL_BRAND,
  emailSnippet,
  isEmailSource,
  tagStyle,
  timeAgo,
  whoseTurn,
} from './scrollFeedShared';

interface AgentOption {
  laui: string;
  name: string;
}

interface Props {
  agents: AgentOption[];
  teams: { laui: string; name: string }[];
  /** URL-controlled: selected team / card / detail tab + a nav setter. */
  teamLaui?: string;
  cardLaui?: string;
  docTab?: string;
  /** URL-controlled browse mode (recent | tags) + active tag name. */
  mode?: 'recent' | 'tags';
  activeTagName?: string;
  onNav?: (partial: {
    team?: string;
    card?: string;
    tab?: string;
    mode?: 'recent' | 'tags';
    tag?: string;
  }) => void;
  /** bump to force a feed reload (e.g. after connecting a tool) */
  reloadSignal?: number;
}

const PROJECTION = [
  'name',
  'description',
  'summary',
  'kind',
  'status',
  'tag',
  'tags',
  'source',
  'source_ref',
  'source_url',
  'email_subject',
  'email_from',
  'email_to',
  'email_cc',
  'email_date',
  'thread_laui',
  'assigned_agent_laui',
  'latest_version_laui',
  'source_wiki_laui',
  'collection_name',
  'parent_laui',
  'created_at',
];

function sourceIcon(source?: string) {
  switch (source) {
    case 'email':
    case 'gmail':
      return <EmailOutlinedIcon sx={{ fontSize: 18 }} />;
    case 'calendar':
      return <EventOutlinedIcon sx={{ fontSize: 18 }} />;
    case 'slack':
      return <TagOutlinedIcon sx={{ fontSize: 18 }} />;
    case 'agent':
      return <SmartToyOutlinedIcon sx={{ fontSize: 18 }} />;
    default:
      return <ArticleOutlinedIcon sx={{ fontSize: 18 }} />;
  }
}

/**
 * Scroll — the AM inbox. Outlook-style master-detail: a left list of the "n
 * things" (doc_wiki cards, Pending/Done/Stats tabs, who's-turn icons, live 🔧
 * activity) and a right pane (Details / Chat / Docs) for the selected item.
 * Lives inside `/agents` behind the Scroll | Chat toggle.
 */
export default function ScrollFeed({
  agents,
  teams,
  teamLaui = '',
  cardLaui,
  docTab,
  mode,
  activeTagName,
  onNav,
  reloadSignal,
}: Props) {
  const [cards, setCards] = useState<DocWikiCard[]>([]);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<'pending' | 'done' | 'stats'>('pending');
  const [activity, setActivity] = useState<Record<string, string>>({});
  const [search, setSearch] = useState('');
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // tag browse (the second way to read the same cards)
  const [viewMode, setViewMode] = useState<'recent' | 'tags'>(mode ?? 'recent');
  const [tagGroups, setTagGroups] = useState<
    { laui: string; name: string; cards: DocWikiCard[] }[]
  >([]);
  const [activeTag, setActiveTag] = useState('');
  const [tagsLoading, setTagsLoading] = useState(false);
  // clicking a card's tag jumps to the tag view filtered to that tag; the group
  // list loads async, so remember the wanted tag and select it once it's in.
  const [pendingTag, setPendingTag] = useState<string | null>(null);

  // browse the team's <team>/tags/<tag> folders → the cards soft-linked under each
  const loadTags = useCallback(async () => {
    if (!teamLaui) {
      setTagGroups([]);
      return;
    }
    setTagsLoading(true);
    try {
      const folders = await getChildCatalogNodesByType(
        teamLaui,
        'folder.ai',
        'view',
        false,
        1,
        100,
      );
      const tagsRoot = (folders.items ?? [])
        .map((n: any) => n.item)
        .find((f: any) => f.name === 'tags');
      if (!tagsRoot) {
        setTagGroups([]);
        return;
      }
      const tagFolders = await getChildCatalogNodesByType(
        tagsRoot.laui,
        'folder.ai',
        'view',
        false,
        1,
        200,
      );
      const subs = (tagFolders.items ?? []).map((n: any) => n.item);
      const groups = await Promise.all(
        subs.map(async (f: any) => {
          const docs = await getChildCatalogNodesByType(f.laui, 'doc_wiki', 'view', false, 1, 200);
          const cards = (docs.items ?? [])
            .map((n: any) => n.item as DocWikiCard)
            .filter((c) => !c.source_wiki_laui);
          return { laui: String(f.laui), name: String(f.name), cards };
        }),
      );
      groups.sort((a, b) => a.name.localeCompare(b.name));
      setTagGroups(groups);
    } catch {
      setTagGroups([]);
    } finally {
      setTagsLoading(false);
    }
  }, [teamLaui]);

  useEffect(() => {
    if (viewMode === 'tags') void loadTags();
  }, [viewMode, loadTags]);

  // URL → state: browse mode + active tag come from the query string (deep-link / back-fwd).
  useEffect(() => {
    if (mode) setViewMode(mode);
  }, [mode]);
  useEffect(() => {
    if (activeTagName) setPendingTag(activeTagName);
  }, [activeTagName]);

  // once the tag folders are in, select the one the user clicked on a card.
  useEffect(() => {
    if (viewMode === 'tags' && pendingTag && tagGroups.length) {
      const g = tagGroups.find((x) => x.name.toLowerCase() === pendingTag.toLowerCase());
      if (g) setActiveTag(g.laui);
      setPendingTag(null);
    }
  }, [viewMode, pendingTag, tagGroups]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      let all: DocWikiCard[];
      if (teamLaui) {
        // scope to one team: its folders (Requests/Knowledge/…) → their doc_wiki cards
        const folders = await getChildCatalogNodesByType(
          teamLaui,
          'folder.ai',
          'view',
          false,
          1,
          100,
        );
        const folderLauis = (folders.items ?? []).map((n: any) => String(n.item.laui));
        const lists = await Promise.all(
          folderLauis.map((f) => getChildCatalogNodesByType(f, 'doc_wiki', 'view', false, 1, 200)),
        );
        all = lists.flatMap((r) => (r.items ?? []).map((n: any) => n.item as DocWikiCard));
      } else {
        const res = await searchCatalogItems('doc_wiki', false, {
          perPage: 200,
          projection: PROJECTION,
        });
        all = (res?.items ?? []) as DocWikiCard[];
      }
      all = all
        .filter((c) => !c.source_wiki_laui)
        .sort((a, b) => String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')));
      setCards(all);
    } catch {
      setCards([]);
    } finally {
      setLoading(false);
    }
  }, [teamLaui]);

  useEffect(() => {
    void load();
    if (viewMode === 'tags') void loadTags();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load, reloadSignal]);

  // default the team filter to Trust Fund (else the first team) — but only ONCE,
  // on first load. After that an empty teamLaui means the user chose "All teams"
  // (in the header dropdown), so we must not snap them back to a team.
  const didDefaultTeam = useRef(false);
  useEffect(() => {
    if (didDefaultTeam.current || !teams.length) return;
    didDefaultTeam.current = true;
    if (!teamLaui) {
      const tf = teams.find((t) => /trust/i.test(t.name));
      onNav?.({ team: (tf ?? teams[0]).laui });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [teams, teamLaui]);

  // live "working…" line: poll in_progress cards' threads for the last tool turn
  const working = useMemo(
    () => cards.filter((c) => c.status === 'in_progress' && c.thread_laui),
    [cards],
  );
  useEffect(() => {
    let cancelled = false;
    const tick = async () => {
      if (cancelled) return;
      const next: Record<string, string> = {};
      let anyRunning = false;
      await Promise.all(
        working.map(async (c) => {
          try {
            const t = await getThread(c.thread_laui as string);
            const lastTool = [...t.turns].reverse().find((x) => x.role === 'tool');
            if (lastTool) next[c.laui] = lastTool.content;
            if (!['success', 'error', 'cancelled', 'cost_halted'].includes(t.state))
              anyRunning = true;
          } catch {
            /* ignore */
          }
        }),
      );
      if (cancelled) return;
      setActivity(next);
      if (anyRunning) pollRef.current = setTimeout(() => void tick(), 4000);
    };
    if (working.length) void tick();
    return () => {
      cancelled = true;
      if (pollRef.current) clearTimeout(pollRef.current);
    };
  }, [working]);

  const pending = useMemo(() => cards.filter((c) => OPEN_STATUSES.has(c.status ?? 'new')), [cards]);
  const done = useMemo(() => cards.filter((c) => DONE_STATUSES.has(c.status ?? '')), [cards]);
  const activeGroup = useMemo(
    () => tagGroups.find((g) => g.laui === activeTag) ?? tagGroups[0],
    [tagGroups, activeTag],
  );
  const base = viewMode === 'tags' ? (activeGroup?.cards ?? []) : tab === 'done' ? done : pending;
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return base;
    return base.filter((c) => {
      const haystack = [
        c.name,
        c.summary,
        c.description,
        c.source,
        c.source_ref,
        c.email_subject,
        c.email_from,
        ...(c.tags ?? []),
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [base, search]);
  const selected = useMemo(() => {
    const pool = [...cards, ...tagGroups.flatMap((g) => g.cards)];
    return pool.find((c) => c.laui === cardLaui) ?? null;
  }, [cards, tagGroups, cardLaui]);

  return (
    <Box sx={{ flex: 1, minWidth: 0, minHeight: 0, display: 'flex', bgcolor: 'var(--bg-primary)' }}>
      {/* LEFT — the list of n things */}
      <Box
        sx={{
          width: 320,
          flexShrink: 0,
          display: 'flex',
          flexDirection: 'column',
          borderRight: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
          bgcolor: 'var(--bg-secondary, #fafafa)',
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 2, py: 1.25 }}>
          <Typography sx={{ fontSize: '1.05rem', fontWeight: 800, color: 'var(--text-primary)' }}>
            Inbox
          </Typography>
          <Chip
            label={`${pending.length}`}
            size="small"
            sx={{
              height: 20,
              fontSize: '0.64rem',
              bgcolor: 'var(--bg-secondary)',
              border: '1px solid rgba(var(--color-text-base), 0.1)',
            }}
          />
          <Box sx={{ flex: 1 }} />
          {/* the two ways to read the same cards */}
          <Box
            sx={{
              display: 'flex',
              borderRadius: 1,
              overflow: 'hidden',
              border: '1px solid rgba(var(--color-text-base), 0.12)',
              flexShrink: 0,
            }}
          >
            {(['recent', 'tags'] as const).map((m) => (
              <Box
                key={m}
                onClick={() => {
                  setViewMode(m);
                  onNav?.({ mode: m });
                }}
                sx={{
                  px: 1,
                  py: 0.35,
                  cursor: 'pointer',
                  fontSize: '0.7rem',
                  fontWeight: viewMode === m ? 700 : 500,
                  bgcolor: viewMode === m ? 'var(--accent-soft)' : 'transparent',
                  color: viewMode === m ? 'var(--text-primary)' : 'var(--text-secondary)',
                }}
              >
                {m === 'recent' ? 'Recent' : 'Tags'}
              </Box>
            ))}
          </Box>
          <Tooltip title="Refresh">
            <IconButton
              size="small"
              onClick={() => {
                void load();
                if (viewMode === 'tags') void loadTags();
              }}
            >
              <RefreshIcon sx={{ fontSize: 17 }} />
            </IconButton>
          </Tooltip>
        </Box>

        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 0.75,
            mx: 1.5,
            mb: 1,
            px: 1,
            py: 0.5,
            borderRadius: 1.5,
            bgcolor: 'var(--bg-secondary)',
            border: '1px solid rgba(var(--color-text-base), 0.1)',
          }}
        >
          <SearchIcon sx={{ fontSize: 16, color: 'var(--text-secondary)' }} />
          <InputBase
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search inbox…"
            sx={{ flex: 1, fontSize: '0.8rem', color: 'var(--text-primary)' }}
          />
          {search && (
            <IconButton size="small" onClick={() => setSearch('')} sx={{ p: 0.25 }}>
              <Typography
                sx={{ fontSize: '0.9rem', color: 'var(--text-secondary)', lineHeight: 1 }}
              >
                ×
              </Typography>
            </IconButton>
          )}
        </Box>

        {viewMode === 'recent' ? (
          <Tabs
            value={tab}
            onChange={(_, v) => setTab(v)}
            variant="fullWidth"
            sx={{
              minHeight: 36,
              borderBottom: '1px solid rgba(var(--color-text-base), 0.06)',
              '& .MuiTabs-indicator': { backgroundColor: SCROLL_BRAND },
            }}
          >
            <Tab
              value="pending"
              label="Pending"
              sx={{ minHeight: 36, textTransform: 'none', fontSize: '0.78rem' }}
            />
            <Tab
              value="done"
              label="Done"
              sx={{ minHeight: 36, textTransform: 'none', fontSize: '0.78rem' }}
            />
            <Tab
              value="stats"
              label="Stats"
              sx={{ minHeight: 36, textTransform: 'none', fontSize: '0.78rem' }}
            />
          </Tabs>
        ) : (
          <Box
            sx={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 0.5,
              px: 1.5,
              py: 1,
              borderBottom: '1px solid rgba(var(--color-text-base), 0.06)',
            }}
          >
            {tagGroups.length === 0 ? (
              <Typography sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                {teamLaui
                  ? 'No tags yet — add tags to cards in Recent view.'
                  : 'Select a team to browse tags.'}
              </Typography>
            ) : (
              tagGroups.map((g) => {
                const on = activeGroup?.laui === g.laui;
                return (
                  <Chip
                    key={g.laui}
                    label={`${g.name} ${g.cards.length}`}
                    size="small"
                    onClick={() => {
                      setActiveTag(g.laui);
                      onNav?.({ tag: g.name });
                    }}
                    sx={{
                      height: 22,
                      fontSize: '0.66rem',
                      fontWeight: on ? 700 : 600,
                      cursor: 'pointer',
                      bgcolor: tagStyle(g.name).bg,
                      color: tagStyle(g.name).fg,
                      outline: on ? `1.5px solid ${tagStyle(g.name).fg}` : 'none',
                    }}
                  />
                );
              })
            )}
          </Box>
        )}

        <Box sx={{ flex: 1, overflow: 'auto', px: 1.5, pt: 1, pb: 2 }}>
          {loading || (viewMode === 'tags' && tagsLoading) ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', mt: 4 }}>
              <CircularProgress size={20} />
            </Box>
          ) : viewMode === 'recent' && tab === 'stats' ? (
            <StatsView pending={pending} done={done} all={cards} />
          ) : shown.length === 0 ? (
            <Typography sx={{ p: 2, fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
              {search.trim()
                ? `No results for "${search.trim()}".`
                : viewMode === 'tags'
                  ? 'No cards under this tag.'
                  : tab === 'done'
                    ? 'Nothing completed yet.'
                    : 'No pending items. Add a document or seed a request.'}
            </Typography>
          ) : (
            shown.map((c) => {
              const active = c.laui === cardLaui;
              const turn = whoseTurn(c.status);
              // source shown on the right, e.g. "gmail:jane@x.com" · "jira:KAN-1".
              const srcRef = isEmailSource(c.source) ? c.email_from || c.source_ref : c.source_ref;
              const srcLabel = c.source ? (srcRef ? `${c.source}:${srcRef}` : c.source) : '';
              return (
                <Box
                  key={c.laui}
                  onClick={() => onNav?.({ card: c.laui, tab: 'details' })}
                  sx={{
                    display: 'flex',
                    gap: 1,
                    p: 1.5,
                    mb: 1,
                    borderRadius: 2,
                    cursor: 'pointer',
                    bgcolor: active ? 'var(--bg-secondary)' : 'transparent',
                    border: active
                      ? `1px solid ${SCROLL_BRAND}`
                      : '1px solid rgba(var(--color-text-base), 0.08)',
                    boxShadow: active ? '0 2px 10px rgba(242,107,74,0.12)' : 'none',
                    transition: 'all 0.12s',
                    '&:hover': { borderColor: SCROLL_BRAND, bgcolor: 'var(--bg-secondary)' },
                  }}
                >
                  <Box sx={{ color: SCROLL_BRAND, mt: 0.25 }}>{sourceIcon(c.source)}</Box>
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                      <Typography
                        sx={{
                          fontSize: '0.85rem',
                          fontWeight: active ? 700 : 600,
                          color: 'var(--text-primary)',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {c.name}
                      </Typography>
                      <Box sx={{ flex: 1 }} />
                      <Typography sx={{ fontSize: '0.62rem', color: 'var(--text-secondary)' }}>
                        {timeAgo(c.created_at)}
                      </Typography>
                    </Box>
                    <Typography
                      sx={{
                        fontSize: '0.68rem',
                        color: 'var(--text-secondary)',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {isEmailSource(c.source)
                        ? [c.email_from, emailSnippet(c.summary)].filter(Boolean).join(' — ')
                        : c.source_ref || c.summary || ''}
                    </Typography>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mt: 0.25 }}>
                      <Typography
                        sx={{
                          fontSize: '0.64rem',
                          color: c.status === 'in_progress' ? '#f59e0b' : 'var(--text-secondary)',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {activity[c.laui]
                          ? `🔧 ${activity[c.laui].slice(0, 28)}…`
                          : `${turn.icon} ${turn.label}`}
                      </Typography>
                      <Box sx={{ flex: 1 }} />
                      {/* center: the card's real tags — click to filter to that tag */}
                      {(c.tags ?? []).slice(0, 3).map((t) => (
                        <Chip
                          key={t}
                          label={t}
                          size="small"
                          clickable
                          onClick={(e) => {
                            e.stopPropagation();
                            setViewMode('tags');
                            setPendingTag(t);
                            onNav?.({ mode: 'tags', tag: t });
                          }}
                          sx={{
                            height: 16,
                            fontSize: '0.56rem',
                            fontWeight: 700,
                            bgcolor: tagStyle(t).bg,
                            color: tagStyle(t).fg,
                            cursor: 'pointer',
                          }}
                        />
                      ))}
                      <Box sx={{ flex: 1 }} />
                      {/* right: the source (gmail:jane@x · jira:KAN-1 · …) */}
                      {srcLabel && (
                        <Typography
                          title={srcLabel}
                          sx={{
                            fontSize: '0.6rem',
                            color: 'var(--text-secondary)',
                            maxWidth: 150,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {srcLabel}
                        </Typography>
                      )}
                    </Box>
                  </Box>
                </Box>
              );
            })
          )}
        </Box>
      </Box>

      {/* RIGHT — detail pane (Details / Chat / Docs) */}
      <DocWikiDetailPanel
        card={selected}
        agents={agents}
        onChanged={() => {
          void load();
          if (viewMode === 'tags') void loadTags();
        }}
        tab={docTab}
        onTabChange={(t) => onNav?.({ tab: t })}
        teamLaui={teamLaui}
      />
    </Box>
  );
}

function StatsView({
  pending,
  done,
  all,
}: {
  pending: DocWikiCard[];
  done: DocWikiCard[];
  all: DocWikiCard[];
}) {
  const byKind = useMemo(() => {
    const m = new Map<string, number>();
    for (const c of all) m.set(c.kind ?? 'knowledge', (m.get(c.kind ?? 'knowledge') ?? 0) + 1);
    return [...m.entries()];
  }, [all]);
  const row = (label: string, value: number | string) => (
    <Box key={label} sx={{ display: 'flex', justifyContent: 'space-between', px: 2, py: 0.75 }}>
      <Typography sx={{ fontSize: '0.82rem', color: 'var(--text-secondary)' }}>{label}</Typography>
      <Typography sx={{ fontSize: '0.82rem', fontWeight: 700, color: 'var(--text-primary)' }}>
        {value}
      </Typography>
    </Box>
  );
  return (
    <Box sx={{ pt: 1 }}>
      {row('Pending', pending.length)}
      {row('Done', done.length)}
      {row('Total', all.length)}
      <Box sx={{ my: 1, borderTop: '1px solid rgba(var(--color-text-base), 0.08)' }} />
      <Typography
        sx={{
          px: 2,
          fontSize: '0.66rem',
          fontWeight: 700,
          color: 'var(--text-secondary)',
          textTransform: 'uppercase',
          letterSpacing: '0.06em',
          mb: 0.5,
        }}
      >
        By kind
      </Typography>
      {byKind.map(([k, n]) => row(k, n))}
    </Box>
  );
}
