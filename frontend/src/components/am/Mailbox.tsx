/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import GroupsOutlinedIcon from '@mui/icons-material/GroupsOutlined';
import MenuIcon from '@mui/icons-material/Menu';
import { Box, Drawer, IconButton, Typography, useMediaQuery, useTheme } from '@mui/material';

import EmptyState from '@/components/ui/EmptyState';
import { addDocTag, getThread, removeDocTag } from '@/services/am.service';
import { getCatalogItemById } from '@/services/catalog.service';

import DocWikiDetailPanel from './DocWikiDetailPanel';
import KnowledgeReader from './KnowledgeReader';
import MailboxFolderRail, { type FolderKey } from './MailboxFolderRail';
import MailboxList, { DEFAULT_VIEW, type MailboxView } from './MailboxList';
import { type DocWikiCard, OPEN_STATUSES, cardKind } from './scrollFeedShared';
import { useMailboxData } from './useMailboxData';

interface AgentOption {
  laui: string;
  name: string;
  parent_laui?: string;
}

interface Props {
  agents: AgentOption[];
  teams: { laui: string; name: string }[];
  teamLaui?: string;
  /** URL: selected folder ('inbox' | 'documents' | 'tag:<name>'), card, detail tab. */
  folder?: string;
  card?: string;
  docTab?: string;
  /** Deep-linked agent action, pointed out on the open card. */
  focusActionLaui?: string;
  onNav: (partial: { team?: string; folder?: string; card?: string; tab?: string }) => void;
  reloadSignal?: number;
  railFooter?: React.ReactNode;
  mainOverride?: React.ReactNode;
}

const VIEW_KEY = 'la_mailbox_view';
const WIDTHS_KEY = 'la_mailbox_widths';

function loadView(): MailboxView {
  try {
    const raw = localStorage.getItem(VIEW_KEY);
    if (raw) return { ...DEFAULT_VIEW, ...(JSON.parse(raw) as Partial<MailboxView>) };
  } catch {
    /* ignore */
  }
  return DEFAULT_VIEW;
}

/**
 * The unified Mailbox — the Outlook/Gmail-style surface that replaces the separate
 * Inbox + Document views. Three panes: folder rail (Inbox/Documents/Labels) │ list
 * (arrange/group/sort/filter/search) │ reading pane (polymorphic by card kind). One
 * team at a time; collapses to a stacked list→item + burger drawer on small screens.
 */
export default function Mailbox({
  agents,
  teams,
  teamLaui,
  folder,
  card,
  docTab,
  focusActionLaui,
  onNav,
  reloadSignal,
  railFooter,
  mainOverride,
}: Props) {
  const theme = useTheme();
  const railInline = useMediaQuery(theme.breakpoints.up('lg')); // rail is a column, else a drawer
  const singlePane = useMediaQuery(theme.breakpoints.down('md')); // one of list/reader at a time
  const [railOpen, setRailOpen] = useState(false);

  const { requests, knowledge, tagGroups, loading, tagsLoading, reload } = useMailboxData(
    teamLaui,
    reloadSignal,
  );

  const [view, setView] = useState<MailboxView>(loadView);
  const updateView = useCallback((partial: Partial<MailboxView>) => {
    setView((v) => {
      const next = { ...v, ...partial };
      try {
        localStorage.setItem(VIEW_KEY, JSON.stringify(next));
      } catch {
        /* ignore */
      }
      return next;
    });
  }, []);

  // draggable pane widths (rail | list), persisted; reader takes the rest.
  const [widths, setWidths] = useState<{ rail: number; list: number }>(() => {
    try {
      const raw = localStorage.getItem(WIDTHS_KEY);
      if (raw)
        return {
          rail: 260,
          list: 340,
          ...(JSON.parse(raw) as Partial<{ rail: number; list: number }>),
        };
    } catch {
      /* ignore */
    }
    return { rail: 260, list: 340 };
  });
  const resize = useCallback((key: 'rail' | 'list', dx: number) => {
    setWidths((w) => {
      const min = key === 'rail' ? 180 : 260;
      const max = key === 'rail' ? 440 : 680;
      const next = { ...w, [key]: Math.min(max, Math.max(min, w[key] + dx)) };
      try {
        localStorage.setItem(WIDTHS_KEY, JSON.stringify(next));
      } catch {
        /* ignore */
      }
      return next;
    });
  }, []);

  // default the team once (the rail needs a team's folder tree; "All teams" has none)
  const didDefault = useRef(false);
  useEffect(() => {
    if (didDefault.current || !teams.length) return;
    didDefault.current = true;
    if (!teamLaui) {
      const tf = teams.find((t) => /trust/i.test(t.name));
      onNav({ team: (tf ?? teams[0]).laui });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [teams, teamLaui]);

  const selectedFolder = (folder as FolderKey) || 'inbox';
  const sourceTag = selectedFolder.startsWith('tag:') ? selectedFolder.slice(4) : null;

  // ── multi-select + tag drag/drop ──
  const [selection, setSelection] = useState<Set<string>>(new Set());
  const [dragIds, setDragIds] = useState<Set<string> | null>(null);
  const [tagBusy, setTagBusy] = useState(false);
  // clear the selection whenever the folder changes
  useEffect(() => {
    setSelection(new Set());
  }, [selectedFolder]);

  const applyTags = useCallback(
    async (ids: string[], add: string | null, remove: string | null) => {
      if (!teamLaui || !ids.length || (!add && !remove) || add === remove) return;
      setTagBusy(true);
      try {
        await Promise.all(
          ids.flatMap((id) => {
            const ops: Promise<unknown>[] = [];
            if (remove) ops.push(removeDocTag(id, remove, teamLaui).catch(() => undefined));
            if (add) ops.push(addDocTag(id, add, teamLaui).catch(() => undefined));
            return ops;
          }),
        );
      } finally {
        setTagBusy(false);
        setSelection(new Set());
        reload();
      }
    },
    [teamLaui, reload],
  );

  // bulk toolbar: move = add target + drop the current tag; add = add only; remove = untag.
  const onBulk = useCallback(
    (kind: 'move' | 'add' | 'remove', tag: string) => {
      const ids = [...selection];
      if (kind === 'remove') void applyTags(ids, null, tag);
      else void applyTags(ids, tag, kind === 'move' ? sourceTag : null);
    },
    [selection, sourceTag, applyTags],
  );

  // drop the dragged cards onto a rail tag (plain = move out of current tag, ctrl/alt = copy)
  const onDropOnTag = useCallback(
    (targetTag: string, copy: boolean) => {
      const ids = [...(dragIds ?? selection)];
      setDragIds(null);
      if (targetTag === sourceTag) return;
      void applyTags(ids, targetTag, !copy && sourceTag ? sourceTag : null);
    },
    [dragIds, selection, sourceTag, applyTags],
  );

  const selectFolder = (f: FolderKey) => {
    onNav({ folder: f, card: undefined });
    setRailOpen(false);
  };

  // the folder's scoped card list + its title
  const { listCards, listTitle } = useMemo(() => {
    if (selectedFolder === 'documents') return { listCards: knowledge, listTitle: 'Documents' };
    if (selectedFolder.startsWith('tag:')) {
      const name = selectedFolder.slice(4);
      return { listCards: tagGroups.find((g) => g.name === name)?.cards ?? [], listTitle: name };
    }
    return { listCards: requests, listTitle: 'Inbox' };
  }, [selectedFolder, requests, knowledge, tagGroups]);

  // resolve the selected card against the FULL pool so a still-existing card survives
  // a folder switch; folder changes also clear `card` (selectFolder) to avoid staleness.
  const pool = useMemo(
    () => [...requests, ...knowledge, ...tagGroups.flatMap((g) => g.cards)],
    [requests, knowledge, tagGroups],
  );
  const pooledCard = useMemo(() => pool.find((c) => c.laui === card) ?? null, [pool, card]);

  // a linked card can be outside the loaded page (or of a kind no folder lists) — fetch it
  const [fetchedCard, setFetchedCard] = useState<DocWikiCard | null>(null);
  const missingCard = !loading && !pooledCard ? card : undefined;
  useEffect(() => {
    if (!missingCard) return;
    let stop = false;
    void getCatalogItemById(missingCard)
      .then((c) => {
        if (!stop) setFetchedCard(c as unknown as DocWikiCard);
      })
      .catch(() => undefined);
    return () => {
      stop = true;
    };
  }, [missingCard]);
  const selectedCard = pooledCard ?? (card && fetchedCard?.laui === card ? fetchedCard : null);

  const requestsUnread = useMemo(
    () => requests.filter((c) => OPEN_STATUSES.has(c.status ?? 'new')).length,
    [requests],
  );

  // live "🔧 working…" line: poll in-progress request threads for the last tool turn
  const [activity, setActivity] = useState<Record<string, string>>({});
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const wasRunningRef = useRef(false);
  const working = useMemo(
    () => requests.filter((c) => c.status === 'in_progress' && c.thread_laui),
    [requests],
  );
  useEffect(() => {
    let cancelled = false;
    // must match AgentChatSurface's TERMINAL set, or a thread parked on
    // idle/awaiting_handover keeps this poll alive forever
    const TERMINAL = [
      'success',
      'error',
      'cancelled',
      'cost_halted',
      'limit_halted',
      'idle',
      'awaiting_handover',
    ];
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
            if (!TERMINAL.includes(t.state)) anyRunning = true;
          } catch {
            /* ignore */
          }
        }),
      );
      if (cancelled) return;
      setActivity(next);
      if (anyRunning) {
        wasRunningRef.current = true;
        pollRef.current = setTimeout(() => void tick(), 4000);
      } else if (wasRunningRef.current) {
        // a watched thread just finished — refresh the cards so their
        // status/badges don't stay stale on in_progress
        wasRunningRef.current = false;
        reload();
      }
    };
    if (working.length) void tick();
    return () => {
      cancelled = true;
      if (pollRef.current) clearTimeout(pollRef.current);
    };
  }, [working, reload]);

  const onChanged = useCallback(() => reload(), [reload]);

  // ── panes ──
  const rail = (
    <MailboxFolderRail
      requestsUnread={requestsUnread}
      requestsTotal={requests.length}
      knowledgeTotal={knowledge.length}
      tagGroups={tagGroups}
      loading={loading}
      tagsLoading={tagsLoading}
      selected={selectedFolder}
      onSelect={selectFolder}
      dragActive={dragIds !== null}
      onDropOnTag={onDropOnTag}
    />
  );

  const list = (
    <MailboxList
      title={listTitle}
      cards={listCards}
      loading={loading || (selectedFolder.startsWith('tag:') && tagsLoading)}
      selectedLaui={card}
      activity={selectedFolder === 'inbox' ? activity : undefined}
      onSelect={(laui) => onNav({ card: laui, tab: 'details' })}
      onTagClick={(t) => selectFolder(`tag:${t}`)}
      view={view}
      onViewChange={updateView}
      selection={selection}
      onSelectionChange={setSelection}
      onDragCards={setDragIds}
      tagNames={tagGroups.map((g) => g.name)}
      sourceTag={sourceTag}
      tagBusy={tagBusy}
      onBulk={onBulk}
    />
  );

  const reader = selectedCard ? (
    cardKind(selectedCard) !== 'request' ? (
      <KnowledgeReader card={selectedCard} />
    ) : (
      <DocWikiDetailPanel
        card={selectedCard}
        agents={agents}
        onChanged={onChanged}
        tab={docTab}
        onTabChange={(t) => onNav({ tab: t })}
        teamLaui={teamLaui}
        focusActionLaui={focusActionLaui}
      />
    )
  ) : (
    <EmptyReader />
  );

  // no team chosen (user picked "All teams") — the rail has no folder tree
  if (!teamLaui && !mainOverride) {
    return (
      <Box
        sx={{
          flex: 1,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 1.5,
          color: 'var(--text-secondary)',
        }}
      >
        <GroupsOutlinedIcon sx={{ fontSize: 44, opacity: 0.35 }} />
        <Typography sx={{ fontSize: '0.9rem' }}>Pick a team to open its mailbox.</Typography>
      </Box>
    );
  }

  const borderR = '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))';
  const railDrawer = (
    <Drawer
      open={railOpen}
      onClose={() => setRailOpen(false)}
      PaperProps={{ sx: { width: 280, bgcolor: 'var(--bg-secondary, #fafafa)' } }}
    >
      {rail}
    </Drawer>
  );

  // compact top bar (burger + context) when the rail isn't an inline column
  const compactBar = !railInline && (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: 0.5,
        px: 1,
        py: 0.5,
        borderBottom: borderR,
      }}
    >
      {singlePane && card ? (
        <IconButton size="small" onClick={() => onNav({ card: undefined })}>
          <ArrowBackIcon sx={{ fontSize: 20 }} />
        </IconButton>
      ) : (
        <IconButton size="small" onClick={() => setRailOpen(true)}>
          <MenuIcon sx={{ fontSize: 20 }} />
        </IconButton>
      )}
      <Typography sx={{ fontSize: '0.82rem', fontWeight: 700, color: 'var(--text-primary)' }}>
        {singlePane && card ? 'Back' : listTitle}
      </Typography>
    </Box>
  );

  return (
    <Box
      sx={{
        flex: 1,
        minWidth: 0,
        minHeight: 0,
        display: 'flex',
        flexDirection: 'column',
        bgcolor: 'var(--bg-primary)',
      }}
    >
      {compactBar}
      <Box sx={{ flex: 1, minHeight: 0, display: 'flex' }}>
        {railInline && (
          <>
            <Box
              sx={{
                width: widths.rail,
                flexShrink: 0,
                borderRight: borderR,
                bgcolor: 'var(--bg-secondary, #fafafa)',
                display: 'flex',
                flexDirection: 'column',
                minHeight: 0,
              }}
            >
              <Box sx={{ flex: 1, minHeight: 0, overflow: 'auto' }}>{rail}</Box>
              {railFooter}
            </Box>
            <ColResizer onResize={(dx) => resize('rail', dx)} />
          </>
        )}
        {!railInline && railDrawer}

        {mainOverride ? (
          <Box sx={{ flex: 1, minWidth: 0, display: 'flex' }}>{mainOverride}</Box>
        ) : singlePane ? (
          // phone: one pane — reader when a card is open, else the list
          <Box sx={{ flex: 1, minWidth: 0 }}>{card ? reader : list}</Box>
        ) : (
          <>
            <Box
              sx={{
                width: widths.list,
                flexShrink: 0,
                borderRight: borderR,
                bgcolor: 'var(--bg-secondary, #fafafa)',
              }}
            >
              {list}
            </Box>
            <ColResizer onResize={(dx) => resize('list', dx)} />
            <Box sx={{ flex: 1, minWidth: 0, display: 'flex' }}>{reader}</Box>
          </>
        )}
      </Box>
    </Box>
  );
}

/**
 * A thin draggable divider. Move/up listeners attach to `window` only for the
 * duration of an active drag (added on mousedown, removed on mouseup) — so merely
 * hovering the handle never resizes, and releasing anywhere ends the drag cleanly.
 */
function ColResizer({ onResize }: { onResize: (dx: number) => void }) {
  const startDrag = (e: React.MouseEvent) => {
    e.preventDefault();
    let lastX = e.clientX;
    const onMove = (ev: MouseEvent) => {
      const dx = ev.clientX - lastX;
      lastX = ev.clientX;
      onResize(dx);
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
  };
  return (
    <Box
      onMouseDown={startDrag}
      sx={{
        width: '6px',
        flexShrink: 0,
        cursor: 'col-resize',
        ml: '-3px',
        zIndex: 1,
        bgcolor: 'transparent',
        transition: 'background 0.15s',
        '&:hover': { bgcolor: 'rgba(242,107,74,0.3)' },
        '&:active': { bgcolor: 'rgba(242,107,74,0.5)' },
      }}
    />
  );
}

function EmptyReader() {
  return (
    <Box sx={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <EmptyState message="Select an item to open it." />
    </Box>
  );
}

export type { DocWikiCard };
