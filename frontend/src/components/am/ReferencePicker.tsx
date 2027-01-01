/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// Searchable multi-select over documents already in the catalog an agent can be
// pointed at. Picked rows become chips on the message, so "which document?" is a
// click instead of typed prose — and the agent receives a real laui rather than
// a name it has to resolve. Generic — any agent surface with `attachments`
// reuses this.
//
// Lists uploads (doc_wiki kind=template_source) and knowledge cards together.
import { useCallback, useEffect, useMemo, useState } from 'react';

import ArticleIcon from '@mui/icons-material/Article';
import SearchIcon from '@mui/icons-material/Search';
import {
  Box,
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  InputAdornment,
  TextField,
  Typography,
} from '@mui/material';

import { searchCatalogItems } from '@/services/catalog.service';

import { SCROLL_BRAND } from './scrollFeedShared';

/** What a picked row hands back to the composer. */
export interface Reference {
  laui: string;
  name: string;
}

interface Row {
  laui: string;
  name?: string;
  status?: string;
  kind?: string;
  collection_name?: string;
  [k: string]: unknown;
}

const PROJECTION = ['name', 'status', 'kind', 'collection_name'];

const str = (v: unknown): string =>
  typeof v === 'string' ? v : typeof v === 'number' ? String(v) : '';

function unwrap(items: unknown[]): Row[] {
  return (items || []).map((it) => {
    const rec = it as Record<string, unknown>;
    return (rec && rec.item ? rec.item : rec) as Row;
  });
}

export default function ReferencePicker({
  open,
  onClose,
  onPick,
  already = [],
  title,
}: {
  open: boolean;
  onClose: () => void;
  onPick: (refs: Reference[]) => void;
  /** Already on the message — shown ticked and immovable rather than duplicated. */
  already?: string[];
  title?: string;
}) {
  const [query, setQuery] = useState('');
  const [rows, setRows] = useState<Row[]>([]);
  const [loading, setLoading] = useState(false);
  const [picked, setPicked] = useState<Record<string, Reference>>({});

  // One search per stored kind — the catalog's item_filter is an equality match
  // (no $in), and paginating everything to filter client-side truncates before
  // it filters.
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const search = (k: string) =>
        searchCatalogItems('doc_wiki', false, {
          filters: { kind: k },
          projection: PROJECTION,
          perPage: 200,
        });
      const [uploads, knowledge] = await Promise.all([
        search('template_source'),
        search('knowledge'),
      ]);
      setRows([...unwrap(uploads.items ?? []), ...unwrap(knowledge.items ?? [])]);
    } catch {
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    setPicked({});
    setQuery('');
  }, [open]);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q
      ? rows.filter((r) =>
          String(r.name ?? '')
            .toLowerCase()
            .includes(q),
        )
      : rows;
  }, [rows, query]);

  const toggle = (row: Row) => {
    setPicked((prev) => {
      const next = { ...prev };
      if (next[row.laui]) delete next[row.laui];
      else next[row.laui] = { laui: row.laui, name: str(row.name) || 'Untitled' };
      return next;
    });
  };

  const chosen = Object.values(picked);

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ pb: 1, fontSize: '1rem' }}>
        {title ?? 'What do you want to add?'}
      </DialogTitle>
      <DialogContent sx={{ p: 0 }}>
        <Box sx={{ px: 3, pb: 1, pt: 1 }}>
          <TextField
            autoFocus
            fullWidth
            size="small"
            placeholder="Search documents…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon sx={{ fontSize: 18 }} />
                </InputAdornment>
              ),
            }}
          />
        </Box>
        <Box sx={{ maxHeight: 340, overflowY: 'auto' }}>
          {loading ? (
            <Typography sx={{ p: 3, fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              Loading…
            </Typography>
          ) : visible.length === 0 ? (
            <Typography sx={{ p: 3, fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              {query ? 'Nothing matches that search.' : 'No documents yet — upload one first.'}
            </Typography>
          ) : (
            visible.map((r) => {
              const isAlready = already.includes(r.laui);
              return (
                <Box
                  key={r.laui}
                  onClick={() => !isAlready && toggle(r)}
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 1,
                    px: 2,
                    py: 0.75,
                    cursor: isAlready ? 'default' : 'pointer',
                    opacity: isAlready ? 0.5 : 1,
                    '&:hover': isAlready ? undefined : { bgcolor: 'var(--bg-tertiary)' },
                  }}
                >
                  <Checkbox
                    size="small"
                    checked={isAlready || !!picked[r.laui]}
                    disabled={isAlready}
                    sx={{ p: 0.5 }}
                  />
                  <ArticleIcon sx={{ fontSize: 16, color: SCROLL_BRAND }} />
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography sx={{ fontSize: '0.82rem', color: 'var(--text-primary)' }} noWrap>
                      {str(r.name) || 'Untitled'}
                    </Typography>
                    {/* Whether the agent can actually SEARCH this one. An
                        unindexed source is the failure the user cannot see
                        otherwise — search_wiki over it just comes back empty. */}
                    <Typography
                      sx={{
                        fontSize: '0.68rem',
                        color: r.collection_name ? 'var(--text-secondary)' : '#b26500',
                      }}
                      noWrap
                    >
                      {r.collection_name
                        ? 'indexed — the agent can search this'
                        : 'not indexed — the agent can open it but not search it'}
                    </Typography>
                  </Box>
                  {isAlready && (
                    <Typography sx={{ fontSize: '0.65rem', color: 'var(--text-secondary)' }}>
                      added
                    </Typography>
                  )}
                </Box>
              );
            })
          )}
        </Box>
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 1.5 }}>
        <Typography sx={{ flex: 1, fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
          {chosen.length ? `${chosen.length} selected` : ''}
        </Typography>
        <Button onClick={onClose} size="small" sx={{ textTransform: 'none' }}>
          Cancel
        </Button>
        <Button
          variant="contained"
          size="small"
          disabled={!chosen.length}
          onClick={() => {
            onPick(chosen);
            onClose();
          }}
          sx={{ textTransform: 'none' }}
        >
          Add
        </Button>
      </DialogActions>
    </Dialog>
  );
}
