/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useMemo, useState } from 'react';

import ExpandLessIcon from '@mui/icons-material/ExpandLess';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import InboxOutlinedIcon from '@mui/icons-material/InboxOutlined';
import LabelOutlinedIcon from '@mui/icons-material/LabelOutlined';
import MenuBookOutlinedIcon from '@mui/icons-material/MenuBookOutlined';
import SearchIcon from '@mui/icons-material/Search';
import { Box, Chip, CircularProgress, InputBase, Typography } from '@mui/material';

import { SCROLL_BRAND, tagStyle } from './scrollFeedShared';
import type { TagGroup } from './useMailboxData';

/** The selected folder key: a system folder or a `tag:<name>` label. */
export type FolderKey = 'inbox' | 'documents' | `tag:${string}`;

interface Props {
  requestsUnread: number;
  requestsTotal: number;
  knowledgeTotal: number;
  tagGroups: TagGroup[];
  loading?: boolean;
  tagsLoading?: boolean;
  selected: FolderKey;
  onSelect: (folder: FolderKey) => void;
  /** a card drag is in progress → tag rows become drop targets. */
  dragActive?: boolean;
  /** cards dropped on a tag (copy = ctrl/alt held → add without removing source). */
  onDropOnTag?: (tagName: string, copy: boolean) => void;
}

/**
 * Level 1 of the Mailbox — the folder rail. Two system folders (Inbox = requests,
 * Documents = knowledge) plus the team's Labels (`tags/*`, Gmail-style stackable
 * categories). Selecting one sets the folder the list is scoped to.
 */
export default function MailboxFolderRail({
  requestsUnread,
  requestsTotal,
  knowledgeTotal,
  tagGroups,
  loading,
  tagsLoading,
  selected,
  onSelect,
  dragActive,
  onDropOnTag,
}: Props) {
  const [labelsOpen, setLabelsOpen] = useState(true);
  const [labelSearch, setLabelSearch] = useState('');
  const [dropTag, setDropTag] = useState<string | null>(null);

  const shownTags = useMemo(() => {
    const needle = labelSearch.trim().toLowerCase();
    return needle ? tagGroups.filter((g) => g.name.toLowerCase().includes(needle)) : tagGroups;
  }, [tagGroups, labelSearch]);

  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: 'column',
        minHeight: 0,
        height: '100%',
        overflow: 'auto',
        py: 1,
      }}
    >
      <FolderRow
        icon={<InboxOutlinedIcon sx={{ fontSize: 18 }} />}
        label="Inbox"
        count={requestsUnread}
        muted={requestsTotal}
        active={selected === 'inbox'}
        bold
        onClick={() => onSelect('inbox')}
      />
      <FolderRow
        icon={<MenuBookOutlinedIcon sx={{ fontSize: 18 }} />}
        label="Documents"
        muted={knowledgeTotal}
        active={selected === 'documents'}
        onClick={() => onSelect('documents')}
      />

      {/* Labels */}
      <Box
        onClick={() => setLabelsOpen((v) => !v)}
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 0.5,
          px: 2,
          pt: 1.5,
          pb: 0.5,
          cursor: 'pointer',
          color: 'var(--text-secondary)',
        }}
      >
        {labelsOpen ? (
          <ExpandLessIcon sx={{ fontSize: 16 }} />
        ) : (
          <ExpandMoreIcon sx={{ fontSize: 16 }} />
        )}
        <LabelOutlinedIcon sx={{ fontSize: 14 }} />
        <Typography
          sx={{
            fontSize: '0.66rem',
            fontWeight: 800,
            textTransform: 'uppercase',
            letterSpacing: '0.06em',
          }}
        >
          Tags
        </Typography>
        <Typography sx={{ fontSize: '0.62rem', opacity: 0.7 }}>· {tagGroups.length}</Typography>
      </Box>

      {labelsOpen && (
        <Box sx={{ px: 1 }}>
          {tagGroups.length > 15 && (
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 0.75,
                px: 1,
                py: 0.4,
                mb: 0.5,
                mx: 0.5,
                borderRadius: 1.5,
                bgcolor: 'var(--bg-secondary)',
                border: '1px solid rgba(var(--color-text-base), 0.1)',
              }}
            >
              <SearchIcon sx={{ fontSize: 15, color: 'var(--text-secondary)' }} />
              <InputBase
                placeholder="Filter tags…"
                value={labelSearch}
                onChange={(e) => setLabelSearch(e.target.value)}
                sx={{ flex: 1, fontSize: '0.76rem' }}
              />
            </Box>
          )}
          {tagsLoading ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 1.5 }}>
              <CircularProgress size={16} />
            </Box>
          ) : tagGroups.length === 0 ? (
            <Typography
              sx={{ px: 1.5, py: 0.5, fontSize: '0.7rem', color: 'var(--text-secondary)' }}
            >
              No tags yet.
            </Typography>
          ) : (
            shownTags.map((g) => {
              const key: FolderKey = `tag:${g.name}`;
              const on = selected === key;
              const isDrop = dropTag === g.name;
              return (
                <Box
                  key={g.laui}
                  onClick={() => onSelect(key)}
                  onDragOver={
                    dragActive
                      ? (e) => {
                          e.preventDefault();
                          e.dataTransfer.dropEffect = e.ctrlKey || e.altKey ? 'copy' : 'move';
                          setDropTag(g.name);
                        }
                      : undefined
                  }
                  onDragLeave={
                    dragActive ? () => setDropTag((t) => (t === g.name ? null : t)) : undefined
                  }
                  onDrop={
                    dragActive
                      ? (e) => {
                          e.preventDefault();
                          setDropTag(null);
                          onDropOnTag?.(g.name, e.ctrlKey || e.altKey);
                        }
                      : undefined
                  }
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 0.75,
                    px: 1.25,
                    py: 0.5,
                    mx: 0.5,
                    borderRadius: 1.5,
                    cursor: 'pointer',
                    bgcolor: isDrop
                      ? 'rgba(242,107,74,0.16)'
                      : on
                        ? 'var(--bg-secondary)'
                        : 'transparent',
                    borderLeft: on ? `3px solid ${SCROLL_BRAND}` : '3px solid transparent',
                    outline: isDrop ? `2px dashed ${SCROLL_BRAND}` : 'none',
                    outlineOffset: '-2px',
                    '&:hover': {
                      bgcolor: isDrop
                        ? 'rgba(242,107,74,0.16)'
                        : 'var(--bg-hover, rgba(var(--color-text-base), 0.03))',
                    },
                  }}
                >
                  <Box
                    sx={{
                      width: 8,
                      height: 8,
                      borderRadius: '50%',
                      bgcolor: tagStyle(g.name).fg,
                      flexShrink: 0,
                    }}
                  />
                  <Typography
                    sx={{
                      flex: 1,
                      fontSize: '0.8rem',
                      fontWeight: on ? 700 : 500,
                      color: 'var(--text-primary)',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {g.name}
                  </Typography>
                  <Typography sx={{ fontSize: '0.66rem', color: 'var(--text-secondary)' }}>
                    {g.cards.length}
                  </Typography>
                </Box>
              );
            })
          )}
        </Box>
      )}

      {loading && (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 1 }}>
          <CircularProgress size={14} />
        </Box>
      )}
    </Box>
  );
}

function FolderRow({
  icon,
  label,
  count,
  muted,
  active,
  bold,
  onClick,
}: {
  icon: React.ReactNode;
  label: string;
  count?: number;
  muted?: number;
  active: boolean;
  bold?: boolean;
  onClick: () => void;
}) {
  return (
    <Box
      onClick={onClick}
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: 1,
        px: 1.75,
        py: 0.85,
        mx: 0.75,
        borderRadius: 1.5,
        cursor: 'pointer',
        color: active ? 'var(--text-primary)' : 'var(--text-secondary)',
        bgcolor: active ? 'var(--bg-secondary)' : 'transparent',
        borderLeft: active ? `3px solid ${SCROLL_BRAND}` : '3px solid transparent',
        '&:hover': {
          bgcolor: active
            ? 'var(--bg-secondary)'
            : 'var(--bg-hover, rgba(var(--color-text-base), 0.03))',
        },
      }}
    >
      <Box sx={{ color: active ? SCROLL_BRAND : 'var(--text-secondary)', display: 'flex' }}>
        {icon}
      </Box>
      <Typography
        sx={{
          flex: 1,
          fontSize: '0.88rem',
          fontWeight: active || bold ? 700 : 500,
          color: 'var(--text-primary)',
        }}
      >
        {label}
      </Typography>
      {count ? (
        <Chip
          label={count}
          size="small"
          sx={{
            height: 18,
            fontSize: '0.62rem',
            fontWeight: 700,
            bgcolor: SCROLL_BRAND,
            color: '#fff',
          }}
        />
      ) : muted ? (
        <Typography sx={{ fontSize: '0.66rem', color: 'var(--text-secondary)' }}>
          {muted}
        </Typography>
      ) : null}
    </Box>
  );
}
