/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useMemo, useRef, useState } from 'react';

import ArticleOutlinedIcon from '@mui/icons-material/ArticleOutlined';
import CloseIcon from '@mui/icons-material/Close';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import DriveFileMoveOutlinedIcon from '@mui/icons-material/DriveFileMoveOutlined';
import EmailOutlinedIcon from '@mui/icons-material/EmailOutlined';
import EventOutlinedIcon from '@mui/icons-material/EventOutlined';
import ExpandLessIcon from '@mui/icons-material/ExpandLess';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import FilterListIcon from '@mui/icons-material/FilterList';
import GitHubIcon from '@mui/icons-material/GitHub';
import LocalOfferOutlinedIcon from '@mui/icons-material/LocalOfferOutlined';
import PsychologyOutlinedIcon from '@mui/icons-material/PsychologyOutlined';
import SearchIcon from '@mui/icons-material/Search';
import SmartToyOutlinedIcon from '@mui/icons-material/SmartToyOutlined';
import SortIcon from '@mui/icons-material/SwapVert';
import TagOutlinedIcon from '@mui/icons-material/Tag';
import ViewAgendaOutlinedIcon from '@mui/icons-material/ViewAgendaOutlined';
import {
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  Divider,
  IconButton,
  InputBase,
  ListItemText,
  Menu,
  MenuItem,
  Tooltip,
  Typography,
} from '@mui/material';

import EmptyState from '@/components/ui/EmptyState';
import { useAuth } from '@/contexts/AuthContext';
import { ink, tint } from '@/styles/colors';

import {
  type DocWikiCard,
  type FilterState,
  type GroupKey,
  SCROLL_BRAND,
  type SortDir,
  type SortKey,
  cardComparator,
  cardKind,
  cardSearchText,
  emailSnippet,
  groupOf,
  isEmailSource,
  matchesFilter,
  tagStyle,
  timeAgo,
  whoseTurn,
} from './scrollFeedShared';

/** The arrange/group/filter/search state — lifted to the URL by the Mailbox shell. */
export interface MailboxView {
  sort: SortKey;
  dir: SortDir;
  group: GroupKey;
  q: string;
  filter: FilterState;
}

export const DEFAULT_VIEW: MailboxView = {
  sort: 'date',
  dir: 'desc',
  group: 'none',
  q: '',
  filter: {},
};

interface Props {
  title: string;
  cards: DocWikiCard[];
  loading?: boolean;
  selectedLaui?: string;
  /** live "🔧 working…" tool line per card laui (inbox only). */
  activity?: Record<string, string>;
  onSelect: (laui: string) => void;
  /** click a card's tag chip → jump to that label folder. */
  onTagClick?: (tag: string) => void;
  view: MailboxView;
  onViewChange: (partial: Partial<MailboxView>) => void;
  // multi-select + tag move/add/remove + drag
  selection: Set<string>;
  onSelectionChange: (next: Set<string>) => void;
  onDragCards: (ids: Set<string> | null) => void;
  tagNames: string[];
  sourceTag: string | null;
  tagBusy?: boolean;
  onBulk: (kind: 'move' | 'add' | 'remove', tag: string) => void;
}

const SORT_KEYS: SortKey[] = ['date', 'status', 'source', 'sender', 'name'];
const SORT_LABEL: Record<SortKey, string> = {
  date: 'Date',
  status: 'Status',
  source: 'Source',
  sender: 'Sender',
  name: 'Name',
};
const GROUP_KEYS: GroupKey[] = ['none', 'status', 'source', 'label', 'date', 'sender'];
const GROUP_LABEL: Record<GroupKey, string> = {
  none: 'No grouping',
  status: 'Status',
  source: 'Source',
  label: 'Tag',
  date: 'Date',
  sender: 'Sender',
};
const STATUS_OPTS = ['new', 'assigned', 'in_progress', 'needs_review', 'done'];
const SOURCE_OPTS = ['email', 'gmail', 'jira', 'slack', 'github', 'agent', 'manual'];
const KIND_OPTS = ['request', 'knowledge', 'metadata'] as const;

function sourceIcon(source?: string) {
  switch (source) {
    case 'email':
    case 'gmail':
      return <EmailOutlinedIcon sx={{ fontSize: 18 }} />;
    case 'calendar':
      return <EventOutlinedIcon sx={{ fontSize: 18 }} />;
    case 'slack':
      return <TagOutlinedIcon sx={{ fontSize: 18 }} />;
    case 'github':
      return <GitHubIcon sx={{ fontSize: 18 }} />;
    case 'agent':
      return <SmartToyOutlinedIcon sx={{ fontSize: 18 }} />;
    default:
      return <ArticleOutlinedIcon sx={{ fontSize: 18 }} />;
  }
}

/**
 * The Mailbox middle column — one polymorphic card list with the full arrange /
 * group / sort / filter / search bar over it. Rows switch template by card kind
 * (request/email vs knowledge/metadata). Purely presentational: it reads a scoped
 * `cards` array + a controlled `view` and reports changes up via `onViewChange`.
 */
export default function MailboxList({
  title,
  cards,
  loading,
  selectedLaui,
  activity,
  onSelect,
  onTagClick,
  view,
  onViewChange,
  selection,
  onSelectionChange,
  onDragCards,
  tagNames,
  sourceTag,
  tagBusy,
  onBulk,
}: Props) {
  const [sortEl, setSortEl] = useState<null | HTMLElement>(null);
  const [groupEl, setGroupEl] = useState<null | HTMLElement>(null);
  const [filterEl, setFilterEl] = useState<null | HTMLElement>(null);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const anchorRef = useRef<string | null>(null);

  const { authState } = useAuth();

  const activeFilterCount =
    (view.filter.unread ? 1 : 0) +
    (view.filter.assignedToMe ? 1 : 0) +
    (view.filter.statuses?.length ?? 0) +
    (view.filter.sources?.length ?? 0) +
    (view.filter.kinds?.length ?? 0);

  // filter → search → sort
  const rows = useMemo(() => {
    const needle = view.q.trim().toLowerCase();
    const out = cards
      .filter((c) => matchesFilter(c, view.filter, authState.user?.email || ''))
      .filter((c) => (needle ? cardSearchText(c).includes(needle) : true));
    out.sort(cardComparator(view.sort, view.dir));
    return out;
  }, [cards, view, authState.user?.email]);

  // group (stable: groups appear in first-seen order after the sort, then by rank)
  const groups = useMemo(() => {
    if (view.group === 'none') return [{ key: 'all', label: '', rank: 0, cards: rows }];
    const map = new Map<
      string,
      { key: string; label: string; rank: number; cards: DocWikiCard[] }
    >();
    for (const c of rows) {
      const g = groupOf(c, view.group);
      const bucket = map.get(g.key) ?? { ...g, cards: [] };
      bucket.cards.push(c);
      map.set(g.key, bucket);
    }
    return [...map.values()].sort((a, b) => a.rank - b.rank || a.label.localeCompare(b.label));
  }, [rows, view.group]);

  // selection interaction — click = open+select one, ⌘/Ctrl = toggle, Shift = range
  const orderedIds = useMemo(() => groups.flatMap((g) => g.cards.map((c) => c.laui)), [groups]);
  const selectOnly = (id: string) => {
    anchorRef.current = id;
    onSelectionChange(new Set([id]));
  };
  const toggleOne = (id: string) => {
    const n = new Set(selection);
    if (n.has(id)) n.delete(id);
    else n.add(id);
    anchorRef.current = id;
    onSelectionChange(n);
  };
  const rangeTo = (id: string) => {
    const a = anchorRef.current;
    const i1 = a ? orderedIds.indexOf(a) : -1;
    const i2 = orderedIds.indexOf(id);
    if (i1 < 0 || i2 < 0) {
      selectOnly(id);
      return;
    }
    const [lo, hi] = i1 < i2 ? [i1, i2] : [i2, i1];
    onSelectionChange(new Set(orderedIds.slice(lo, hi + 1)));
  };
  const rowClick = (id: string, e: React.MouseEvent) => {
    if (e.metaKey || e.ctrlKey) {
      e.preventDefault();
      toggleOne(id);
    } else if (e.shiftKey) {
      e.preventDefault();
      rangeTo(id);
    } else {
      selectOnly(id);
      onSelect(id);
    }
  };
  const rowDragStart = (id: string, e: React.DragEvent) => {
    const ids = selection.has(id) ? selection : new Set([id]);
    if (!selection.has(id)) selectOnly(id);
    onDragCards(ids);
    e.dataTransfer.effectAllowed = 'copyMove';
    try {
      e.dataTransfer.setData('text/plain', `${ids.size} item(s)`);
    } catch {
      /* ignore */
    }
  };

  const toggleFilterArray = (field: 'statuses' | 'sources' | 'kinds', value: string) => {
    const cur = (view.filter[field] as string[] | undefined) ?? [];
    const next = cur.includes(value) ? cur.filter((v) => v !== value) : [...cur, value];
    onViewChange({ filter: { ...view.filter, [field]: next.length ? next : undefined } });
  };

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', minHeight: 0, height: '100%' }}>
      {/* title + count */}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 2, pt: 1.25, pb: 0.5 }}>
        <Typography sx={{ fontSize: '1.05rem', fontWeight: 800, color: 'var(--text-primary)' }}>
          {title}
        </Typography>
        <Chip
          label={`${rows.length}`}
          size="small"
          sx={{
            height: 20,
            fontSize: '0.64rem',
            bgcolor: 'var(--bg-secondary)',
            border: '1px solid rgba(var(--color-text-base), 0.1)',
          }}
        />
      </Box>

      {selection.size > 0 && (
        <SelectionBar
          count={selection.size}
          tagNames={tagNames}
          sourceTag={sourceTag}
          selectedTags={[
            ...new Set(cards.filter((c) => selection.has(c.laui)).flatMap((c) => c.tags ?? [])),
          ]}
          busy={tagBusy}
          onBulk={onBulk}
          onClear={() => onSelectionChange(new Set())}
        />
      )}

      {/* arrange / group / filter / search bar */}
      <Box sx={{ px: 1.5, pb: 1, borderBottom: '1px solid rgba(var(--color-text-base), 0.06)' }}>
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 0.5,
            px: 1.25,
            py: 0.5,
            mb: 0.75,
            borderRadius: 2,
            bgcolor: 'var(--bg-secondary)',
            border: '1px solid rgba(var(--color-text-base), 0.1)',
          }}
        >
          <SearchIcon sx={{ fontSize: 18, color: 'var(--text-secondary)' }} />
          <InputBase
            placeholder={`Search ${title.toLowerCase()}…`}
            value={view.q}
            onChange={(e) => onViewChange({ q: e.target.value })}
            sx={{ flex: 1, fontSize: '0.82rem' }}
          />
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
          <BarButton
            icon={<SortIcon sx={{ fontSize: 16 }} />}
            label={`${SORT_LABEL[view.sort]} ${view.dir === 'asc' ? '↑' : '↓'}`}
            onClick={(e) => setSortEl(e.currentTarget)}
          />
          <BarButton
            icon={<ViewAgendaOutlinedIcon sx={{ fontSize: 15 }} />}
            label={view.group === 'none' ? 'Group' : GROUP_LABEL[view.group]}
            active={view.group !== 'none'}
            onClick={(e) => setGroupEl(e.currentTarget)}
          />
          <BarButton
            icon={<FilterListIcon sx={{ fontSize: 16 }} />}
            label={activeFilterCount ? `Filter · ${activeFilterCount}` : 'Filter'}
            active={activeFilterCount > 0}
            onClick={(e) => setFilterEl(e.currentTarget)}
          />
          <Box sx={{ flex: 1 }} />
          {(activeFilterCount > 0 || view.q || view.group !== 'none') && (
            <Tooltip title="Reset view">
              <IconButton
                size="small"
                onClick={() => onViewChange({ q: '', group: 'none', filter: {} })}
              >
                <Typography sx={{ fontSize: '0.66rem', color: 'var(--text-secondary)' }}>
                  Reset
                </Typography>
              </IconButton>
            </Tooltip>
          )}
        </Box>
      </Box>

      {/* Sort menu */}
      <Menu anchorEl={sortEl} open={Boolean(sortEl)} onClose={() => setSortEl(null)}>
        {SORT_KEYS.map((k) => (
          <MenuItem
            key={k}
            selected={view.sort === k}
            onClick={() => {
              onViewChange({ sort: k });
              setSortEl(null);
            }}
            sx={{ fontSize: '0.82rem' }}
          >
            {SORT_LABEL[k]}
          </MenuItem>
        ))}
        <Divider />
        <MenuItem
          onClick={() => {
            onViewChange({ dir: view.dir === 'asc' ? 'desc' : 'asc' });
            setSortEl(null);
          }}
          sx={{ fontSize: '0.82rem' }}
        >
          {view.dir === 'asc' ? 'Descending ↓' : 'Ascending ↑'}
        </MenuItem>
      </Menu>

      {/* Group menu */}
      <Menu anchorEl={groupEl} open={Boolean(groupEl)} onClose={() => setGroupEl(null)}>
        {GROUP_KEYS.map((k) => (
          <MenuItem
            key={k}
            selected={view.group === k}
            onClick={() => {
              onViewChange({ group: k });
              setGroupEl(null);
            }}
            sx={{ fontSize: '0.82rem' }}
          >
            {GROUP_LABEL[k]}
          </MenuItem>
        ))}
      </Menu>

      {/* Filter menu */}
      <Menu
        anchorEl={filterEl}
        open={Boolean(filterEl)}
        onClose={() => setFilterEl(null)}
        PaperProps={{ sx: { maxHeight: 460 } }}
      >
        <MenuItem
          onClick={() => onViewChange({ filter: { ...view.filter, unread: !view.filter.unread } })}
          sx={{ fontSize: '0.82rem' }}
        >
          <Checkbox size="small" checked={Boolean(view.filter.unread)} sx={{ p: 0.5, mr: 1 }} />
          <ListItemText primaryTypographyProps={{ fontSize: '0.82rem' }}>
            Unread / open only
          </ListItemText>
        </MenuItem>
        <MenuItem
          onClick={() =>
            onViewChange({ filter: { ...view.filter, assignedToMe: !view.filter.assignedToMe } })
          }
          sx={{ fontSize: '0.82rem' }}
        >
          <Checkbox
            size="small"
            checked={Boolean(view.filter.assignedToMe)}
            sx={{ p: 0.5, mr: 1 }}
          />
          <ListItemText primaryTypographyProps={{ fontSize: '0.82rem' }}>
            Assigned To Me
          </ListItemText>
        </MenuItem>
        <Divider />
        <FilterHeader label="Status" />
        {STATUS_OPTS.map((s) => (
          <MenuItem
            key={s}
            onClick={() => toggleFilterArray('statuses', s)}
            sx={{ fontSize: '0.82rem', py: 0.25 }}
          >
            <Checkbox
              size="small"
              checked={(view.filter.statuses ?? []).includes(s)}
              sx={{ p: 0.5, mr: 1 }}
            />
            <ListItemText primaryTypographyProps={{ fontSize: '0.82rem' }}>
              {whoseTurn(s).label}
            </ListItemText>
          </MenuItem>
        ))}
        <Divider />
        <FilterHeader label="Source" />
        {SOURCE_OPTS.map((s) => (
          <MenuItem
            key={s}
            onClick={() => toggleFilterArray('sources', s)}
            sx={{ fontSize: '0.82rem', py: 0.25 }}
          >
            <Checkbox
              size="small"
              checked={(view.filter.sources ?? []).includes(s)}
              sx={{ p: 0.5, mr: 1 }}
            />
            <ListItemText primaryTypographyProps={{ fontSize: '0.82rem' }}>{s}</ListItemText>
          </MenuItem>
        ))}
        <Divider />
        <FilterHeader label="Kind" />
        {KIND_OPTS.map((s) => (
          <MenuItem
            key={s}
            onClick={() => toggleFilterArray('kinds', s)}
            sx={{ fontSize: '0.82rem', py: 0.25 }}
          >
            <Checkbox
              size="small"
              checked={(view.filter.kinds ?? []).includes(s)}
              sx={{ p: 0.5, mr: 1 }}
            />
            <ListItemText primaryTypographyProps={{ fontSize: '0.82rem' }}>{s}</ListItemText>
          </MenuItem>
        ))}
      </Menu>

      {/* rows */}
      <Box sx={{ flex: 1, overflow: 'auto', px: 1.5, pt: 1, pb: 2 }}>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', mt: 4 }}>
            <CircularProgress size={20} />
          </Box>
        ) : rows.length === 0 ? (
          <EmptyState
            message={
              view.q || activeFilterCount ? 'Nothing matches this view.' : 'Nothing here yet.'
            }
          />
        ) : (
          groups.map((g) => {
            const isCollapsed = collapsed.has(g.key);
            return (
              <Box key={g.key}>
                {view.group !== 'none' && (
                  <Box
                    onClick={() =>
                      setCollapsed((prev) => {
                        const n = new Set(prev);
                        if (n.has(g.key)) n.delete(g.key);
                        else n.add(g.key);
                        return n;
                      })
                    }
                    sx={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 0.5,
                      px: 0.5,
                      pt: 1.25,
                      pb: 0.5,
                      cursor: 'pointer',
                      color: 'var(--text-secondary)',
                    }}
                  >
                    {isCollapsed ? (
                      <ExpandMoreIcon sx={{ fontSize: 16 }} />
                    ) : (
                      <ExpandLessIcon sx={{ fontSize: 16 }} />
                    )}
                    <Typography
                      sx={{
                        fontSize: '0.66rem',
                        fontWeight: 800,
                        textTransform: 'uppercase',
                        letterSpacing: '0.06em',
                      }}
                    >
                      {g.label || '—'}
                    </Typography>
                    <Typography sx={{ fontSize: '0.64rem', opacity: 0.7 }}>
                      · {g.cards.length}
                    </Typography>
                  </Box>
                )}
                {!isCollapsed &&
                  g.cards.map((c) => (
                    <MailRow
                      key={c.laui}
                      card={c}
                      active={c.laui === selectedLaui}
                      selected={selection.has(c.laui)}
                      selectionActive={selection.size > 0}
                      activity={activity?.[c.laui]}
                      onRowClick={(e) => rowClick(c.laui, e)}
                      onCheck={() => toggleOne(c.laui)}
                      onDragStart={(e) => rowDragStart(c.laui, e)}
                      onDragEnd={() => onDragCards(null)}
                      onTagClick={onTagClick}
                    />
                  ))}
              </Box>
            );
          })
        )}
      </Box>
    </Box>
  );
}

function BarButton({
  icon,
  label,
  active,
  onClick,
}: {
  icon: React.ReactNode;
  label: string;
  active?: boolean;
  onClick: (e: React.MouseEvent<HTMLElement>) => void;
}) {
  return (
    <Box
      onClick={onClick}
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: 0.4,
        px: 0.9,
        py: 0.35,
        borderRadius: 1.5,
        cursor: 'pointer',
        fontSize: '0.7rem',
        fontWeight: 600,
        color: active ? 'var(--text-primary)' : 'var(--text-secondary)',
        bgcolor: active ? 'var(--accent-soft)' : 'transparent',
        border: '1px solid',
        borderColor: active ? SCROLL_BRAND : 'rgba(var(--color-text-base), 0.12)',
        '&:hover': { borderColor: SCROLL_BRAND },
      }}
    >
      {icon}
      {label}
    </Box>
  );
}

function FilterHeader({ label }: { label: string }) {
  return (
    <Typography
      sx={{
        px: 2,
        pt: 0.5,
        pb: 0.25,
        fontSize: '0.62rem',
        fontWeight: 800,
        textTransform: 'uppercase',
        letterSpacing: '0.06em',
        color: 'var(--text-secondary)',
      }}
    >
      {label}
    </Typography>
  );
}

/** The bulk-action strip shown when rows are selected: Move to · Add tag · Remove. */
function SelectionBar({
  count,
  tagNames,
  sourceTag,
  selectedTags,
  busy,
  onBulk,
  onClear,
}: {
  count: number;
  tagNames: string[];
  sourceTag: string | null;
  selectedTags: string[];
  busy?: boolean;
  onBulk: (kind: 'move' | 'add' | 'remove', tag: string) => void;
  onClear: () => void;
}) {
  const [moveEl, setMoveEl] = useState<null | HTMLElement>(null);
  const [addEl, setAddEl] = useState<null | HTMLElement>(null);
  const [removeEl, setRemoveEl] = useState<null | HTMLElement>(null);
  const btnSx = {
    textTransform: 'none' as const,
    color: SCROLL_BRAND,
    fontSize: '0.78rem',
    minWidth: 0,
  };
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: 0.25,
        px: 1,
        py: 0.5,
        borderBottom: '1px solid rgba(var(--color-text-base), 0.06)',
        bgcolor: 'rgba(242,107,74,0.06)',
      }}
    >
      {busy ? (
        <CircularProgress size={14} sx={{ mx: 0.5, color: SCROLL_BRAND }} />
      ) : (
        <Typography
          sx={{
            px: 0.75,
            fontSize: '0.72rem',
            fontWeight: 800,
            color: SCROLL_BRAND,
            whiteSpace: 'nowrap',
          }}
        >
          {count} selected
        </Typography>
      )}
      <Button
        size="small"
        startIcon={<DriveFileMoveOutlinedIcon sx={{ fontSize: 17 }} />}
        onClick={(e) => setMoveEl(e.currentTarget)}
        disabled={busy}
        sx={btnSx}
      >
        Move to
      </Button>
      <Button
        size="small"
        startIcon={<LocalOfferOutlinedIcon sx={{ fontSize: 16 }} />}
        onClick={(e) => setAddEl(e.currentTarget)}
        disabled={busy}
        sx={btnSx}
      >
        Add tag
      </Button>
      <Button
        size="small"
        startIcon={<DeleteOutlineIcon sx={{ fontSize: 17 }} />}
        onClick={(e) => setRemoveEl(e.currentTarget)}
        disabled={busy || selectedTags.length === 0}
        sx={btnSx}
      >
        Remove
      </Button>
      <Box sx={{ flex: 1 }} />
      <Tooltip title="Clear selection">
        <IconButton size="small" onClick={onClear}>
          <CloseIcon sx={{ fontSize: 17 }} />
        </IconButton>
      </Tooltip>
      <TagPickMenu
        anchor={moveEl}
        onClose={() => setMoveEl(null)}
        tags={tagNames.filter((t) => t !== sourceTag)}
        allowNew
        onPick={(t) => {
          onBulk('move', t);
          setMoveEl(null);
        }}
      />
      <TagPickMenu
        anchor={addEl}
        onClose={() => setAddEl(null)}
        tags={tagNames}
        allowNew
        onPick={(t) => {
          onBulk('add', t);
          setAddEl(null);
        }}
      />
      <TagPickMenu
        anchor={removeEl}
        onClose={() => setRemoveEl(null)}
        tags={selectedTags}
        onPick={(t) => {
          onBulk('remove', t);
          setRemoveEl(null);
        }}
      />
    </Box>
  );
}

/** A menu that lists tags (colored dots) with an optional "new tag" text entry. */
function TagPickMenu({
  anchor,
  onClose,
  tags,
  allowNew,
  onPick,
}: {
  anchor: null | HTMLElement;
  onClose: () => void;
  tags: string[];
  allowNew?: boolean;
  onPick: (tag: string) => void;
}) {
  const [nt, setNt] = useState('');
  return (
    <Menu
      anchorEl={anchor}
      open={Boolean(anchor)}
      onClose={onClose}
      PaperProps={{ sx: { maxHeight: 380, minWidth: 200 } }}
    >
      {allowNew && (
        <Box sx={{ px: 1, py: 0.5 }} onKeyDown={(e) => e.stopPropagation()}>
          <InputBase
            autoFocus
            placeholder="New tag…"
            value={nt}
            onChange={(e) => setNt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && nt.trim()) {
                onPick(nt.trim().toLowerCase());
                setNt('');
              }
            }}
            sx={{
              width: '100%',
              fontSize: '0.8rem',
              px: 1,
              py: 0.25,
              border: '1px solid rgba(var(--color-text-base), 0.15)',
              borderRadius: 1,
            }}
          />
        </Box>
      )}
      {allowNew && tags.length > 0 && <Divider />}
      {tags.length === 0 && !allowNew && (
        <MenuItem disabled sx={{ fontSize: '0.8rem' }}>
          No tags on the selection.
        </MenuItem>
      )}
      {tags.map((t) => (
        <MenuItem key={t} onClick={() => onPick(t)} sx={{ fontSize: '0.82rem', gap: 1 }}>
          <Box
            sx={{
              width: 8,
              height: 8,
              borderRadius: '50%',
              bgcolor: tagStyle(t).fg,
              flexShrink: 0,
            }}
          />
          {t}
        </MenuItem>
      ))}
    </Menu>
  );
}

/** A clickable colored tag chip → jumps to that label folder. */
function TagChip({ tag, onTagClick }: { tag: string; onTagClick?: (t: string) => void }) {
  return (
    <Chip
      label={tag}
      size="small"
      clickable={Boolean(onTagClick)}
      onClick={
        onTagClick
          ? (e) => {
              e.stopPropagation();
              onTagClick(tag);
            }
          : undefined
      }
      sx={{
        height: 16,
        fontSize: '0.56rem',
        fontWeight: 700,
        bgcolor: tagStyle(tag).bg,
        color: tagStyle(tag).fg,
        cursor: onTagClick ? 'pointer' : 'default',
      }}
    />
  );
}

/** One row — request/email template or knowledge/metadata template, by card kind. */
function MailRow({
  card,
  active,
  selected,
  selectionActive,
  activity,
  onRowClick,
  onCheck,
  onDragStart,
  onDragEnd,
  onTagClick,
}: {
  card: DocWikiCard;
  active: boolean;
  selected: boolean;
  selectionActive: boolean;
  activity?: string;
  onRowClick: (e: React.MouseEvent) => void;
  onCheck: () => void;
  onDragStart: (e: React.DragEvent) => void;
  onDragEnd: () => void;
  onTagClick?: (t: string) => void;
}) {
  const kind = cardKind(card);
  const isDoc = kind !== 'request';
  const meta = kind === 'metadata';
  const turn = whoseTurn(card.status);
  const srcRef = isEmailSource(card.source) ? card.email_from || card.source_ref : card.source_ref;
  const srcLabel = card.source ? (srcRef ? `${card.source}:${srcRef}` : card.source) : '';
  const tags = card.tags ?? [];

  return (
    <Box
      draggable
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      onClick={onRowClick}
      sx={{
        display: 'flex',
        gap: 1,
        p: 1.5,
        mb: 1,
        borderRadius: 2,
        cursor: 'pointer',
        bgcolor: selected
          ? 'rgba(242,107,74,0.08)'
          : active
            ? 'var(--bg-secondary)'
            : 'transparent',
        border:
          active || selected
            ? `1px solid ${SCROLL_BRAND}`
            : '1px solid rgba(var(--color-text-base), 0.08)',
        boxShadow: active ? '0 2px 10px rgba(242,107,74,0.12)' : 'none',
        transition: 'all 0.12s',
        '& .rowcheck': {
          opacity: selected || selectionActive ? 1 : 0,
          transition: 'opacity 0.12s',
        },
        '&:hover': {
          borderColor: SCROLL_BRAND,
          bgcolor: selected ? 'rgba(242,107,74,0.08)' : 'var(--bg-secondary)',
          '& .rowcheck': { opacity: 1 },
        },
      }}
    >
      <Checkbox
        className="rowcheck"
        size="small"
        checked={selected}
        onClick={(e) => {
          e.stopPropagation();
          onCheck();
        }}
        sx={{ p: 0, mt: 0.15, alignSelf: 'flex-start' }}
      />
      <Box sx={{ color: meta ? '#7c3aed' : SCROLL_BRAND, mt: 0.25, display: 'flex' }}>
        {isDoc ? (
          meta ? (
            <PsychologyOutlinedIcon sx={{ fontSize: 18 }} />
          ) : (
            <ArticleOutlinedIcon sx={{ fontSize: 18 }} />
          )
        ) : (
          sourceIcon(card.source)
        )}
      </Box>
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
            {card.alias || card.name}
          </Typography>
          <Box sx={{ flex: 1 }} />
          <Typography sx={{ fontSize: '0.62rem', color: 'var(--text-secondary)' }}>
            {timeAgo(card.created_at)}
          </Typography>
        </Box>

        {isDoc ? (
          <>
            {card.summary && (
              <Typography
                sx={{
                  fontSize: '0.72rem',
                  color: 'var(--text-secondary)',
                  display: '-webkit-box',
                  WebkitLineClamp: 2,
                  WebkitBoxOrient: 'vertical',
                  overflow: 'hidden',
                }}
              >
                {card.summary}
              </Typography>
            )}
            <Box
              sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mt: 0.5, flexWrap: 'wrap' }}
            >
              <Chip
                label={meta ? 'metadata' : 'knowledge'}
                size="small"
                sx={{
                  height: 16,
                  fontSize: '0.56rem',
                  fontWeight: 700,
                  bgcolor: meta ? tint('#ede9fe', '#7c3aed') : tint('#ffe9e2', '#c2410c'),
                  color: ink(meta ? '#7c3aed' : '#c2410c'),
                }}
              />
              {!meta && typeof card.chunk_count === 'number' && (
                <Chip
                  label={`${card.chunk_count} chunks`}
                  size="small"
                  sx={{
                    height: 16,
                    fontSize: '0.56rem',
                    bgcolor: 'var(--bg-tertiary)',
                    color: 'var(--text-secondary)',
                  }}
                />
              )}
              {tags.map((t) => (
                <TagChip key={t} tag={t} onTagClick={onTagClick} />
              ))}
            </Box>
          </>
        ) : (
          <>
            <Typography
              sx={{
                fontSize: '0.68rem',
                color: 'var(--text-secondary)',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
            >
              {isEmailSource(card.source)
                ? [card.email_from, emailSnippet(card.summary)].filter(Boolean).join(' — ')
                : card.source_ref || card.summary || ''}
            </Typography>
            {/* line 3: whose-turn / activity · doc count · source */}
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mt: 0.25 }}>
              <Typography
                sx={{
                  fontSize: '0.64rem',
                  color: card.status === 'in_progress' ? '#f59e0b' : 'var(--text-secondary)',
                  whiteSpace: 'nowrap',
                }}
              >
                {activity ? `${activity.slice(0, 28)}…` : `${turn.icon} ${turn.label}`}
              </Typography>
              {typeof card.docCount === 'number' && card.docCount > 0 && (
                <Tooltip title={`${card.docCount} document${card.docCount === 1 ? '' : 's'}`}>
                  <Chip
                    label={`📄 ${card.docCount}`}
                    size="small"
                    sx={{
                      height: 16,
                      fontSize: '0.56rem',
                      fontWeight: 700,
                      bgcolor: tint('#eef2ff', '#4f46e5'),
                      color: ink('#4f46e5'),
                    }}
                  />
                </Tooltip>
              )}
              <Box sx={{ flex: 1 }} />
              {srcLabel && (
                <Typography
                  title={srcLabel}
                  sx={{
                    fontSize: '0.6rem',
                    color: 'var(--text-secondary)',
                    maxWidth: 170,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {srcLabel}
                </Typography>
              )}
            </Box>
            {/* line 4: tags wrap (click → filter to that label) */}
            {tags.length > 0 && (
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, mt: 0.5 }}>
                {tags.map((t) => (
                  <TagChip key={t} tag={t} onTagClick={onTagClick} />
                ))}
              </Box>
            )}
          </>
        )}
      </Box>
    </Box>
  );
}
