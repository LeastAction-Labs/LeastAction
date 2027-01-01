/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useState } from 'react';

import ArticleOutlinedIcon from '@mui/icons-material/ArticleOutlined';
import AutoAwesomeMotionOutlinedIcon from '@mui/icons-material/AutoAwesomeMotionOutlined';
import DownloadOutlinedIcon from '@mui/icons-material/DownloadOutlined';
import PsychologyOutlinedIcon from '@mui/icons-material/PsychologyOutlined';
import SearchIcon from '@mui/icons-material/Search';
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  InputBase,
  Menu,
  MenuItem,
  Tooltip,
  Typography,
} from '@mui/material';

import MarkdownRenderer from '@/components/browse/MarkdownRenderer';
import { type WikiSearchHit, downloadDoc, searchWiki } from '@/services/am.service';
import { getCatalogItemById } from '@/services/catalog.service';

import { type DocWikiCard, SCROLL_BRAND, isMetadata } from './scrollFeedShared';

/**
 * The document reader — the Mailbox reading pane for a knowledge / metadata card.
 * Shows the body, a semantic "ask this base" search for vectorised knowledge, and
 * Word/PDF export. Extracted from KnowledgeLibrary so the unified Mailbox can reuse it.
 */
export default function KnowledgeReader({ card }: { card: DocWikiCard | null }) {
  const [body, setBody] = useState('');
  const [bodyLoading, setBodyLoading] = useState(false);
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<WikiSearchHit[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [dlAnchor, setDlAnchor] = useState<null | HTMLElement>(null);
  const [dlBusy, setDlBusy] = useState<'docx' | 'pdf' | null>(null);

  const meta = card ? isMetadata(card) : false;

  useEffect(() => {
    setQuery('');
    setHits(null);
    setBody('');
    if (!card?.laui) return;
    setBodyLoading(true);
    void (async () => {
      try {
        const full: any = await getCatalogItemById(String(card.laui));
        setBody(full?.body || full?.summary || '');
      } catch {
        setBody('');
      } finally {
        setBodyLoading(false);
      }
    })();
  }, [card?.laui]);

  const runSearch = useCallback(async () => {
    if (!card?.laui || !query.trim()) return;
    setSearching(true);
    try {
      const res = await searchWiki(card.laui, query.trim(), 6);
      setHits(res.results ?? []);
    } catch {
      setHits([]);
    } finally {
      setSearching(false);
    }
  }, [card?.laui, query]);

  const downloadAs = useCallback(
    async (format: 'docx' | 'pdf') => {
      if (!card || !body.trim()) return;
      setDlAnchor(null);
      setDlBusy(format);
      try {
        const safe =
          (card.name || 'document').replace(/[^A-Za-z0-9._ -]/g, '_').trim() || 'document';
        await downloadDoc(body, safe, format, card.name);
      } catch {
        /* ignore */
      } finally {
        setDlBusy(null);
      }
    },
    [card, body],
  );

  if (!card) {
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
        <AutoAwesomeMotionOutlinedIcon sx={{ fontSize: 44, opacity: 0.35 }} />
        <Typography sx={{ fontSize: '0.9rem' }}>Select a document to read it.</Typography>
      </Box>
    );
  }

  return (
    <Box sx={{ flex: 1, minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      {/* header */}
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 1,
          px: 2.5,
          py: 1.5,
          borderBottom: '1px solid rgba(var(--color-text-base), 0.06)',
        }}
      >
        <Box sx={{ color: meta ? '#7c3aed' : SCROLL_BRAND, display: 'flex' }}>
          {meta ? (
            <PsychologyOutlinedIcon sx={{ fontSize: 22 }} />
          ) : (
            <ArticleOutlinedIcon sx={{ fontSize: 22 }} />
          )}
        </Box>
        <Box sx={{ minWidth: 0 }}>
          <Typography
            sx={{
              fontSize: '1rem',
              fontWeight: 800,
              color: 'var(--text-primary)',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {card.name}
          </Typography>
          <Typography sx={{ fontSize: '0.68rem', color: 'var(--text-secondary)' }}>
            {meta ? 'Metadata · description only' : 'Knowledge · vector-searchable'}
            {typeof card.doc_count === 'number' ? ` · ${card.doc_count} doc(s)` : ''}
            {!meta && typeof card.chunk_count === 'number' ? ` · ${card.chunk_count} chunks` : ''}
          </Typography>
        </Box>
        <Box sx={{ flex: 1 }} />
        <Tooltip title="Download as Word or PDF">
          <span>
            <Button
              size="small"
              disabled={!body.trim() || bodyLoading || dlBusy !== null}
              startIcon={
                dlBusy ? (
                  <CircularProgress size={14} />
                ) : (
                  <DownloadOutlinedIcon sx={{ fontSize: 16 }} />
                )
              }
              onClick={(e) => setDlAnchor(e.currentTarget)}
              sx={{ textTransform: 'none', color: SCROLL_BRAND }}
            >
              Download
            </Button>
          </span>
        </Tooltip>
        <Menu anchorEl={dlAnchor} open={Boolean(dlAnchor)} onClose={() => setDlAnchor(null)}>
          <MenuItem onClick={() => void downloadAs('docx')} sx={{ fontSize: '0.82rem', gap: 1 }}>
            <DownloadOutlinedIcon sx={{ fontSize: 16 }} /> Word (.docx)
          </MenuItem>
          <MenuItem onClick={() => void downloadAs('pdf')} sx={{ fontSize: '0.82rem', gap: 1 }}>
            <DownloadOutlinedIcon sx={{ fontSize: 16 }} /> PDF (.pdf)
          </MenuItem>
        </Menu>
      </Box>

      <Box sx={{ flex: 1, overflow: 'auto', p: 2.5 }}>
        {/* Semantic search — only for vectorised (full) knowledge */}
        {!meta && card.collection_name && (
          <Box
            sx={{
              mb: 2.5,
              p: 1.5,
              borderRadius: 2,
              border: '1px solid rgba(var(--color-text-base), 0.08)',
              bgcolor: 'var(--bg-secondary, #fafafa)',
            }}
          >
            <Typography sx={{ fontSize: '0.76rem', fontWeight: 700, mb: 1 }}>
              Ask this knowledge base
            </Typography>
            <Box sx={{ display: 'flex', gap: 1 }}>
              <Box
                sx={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 1,
                  px: 1.25,
                  py: 0.5,
                  flex: 1,
                  borderRadius: 1.5,
                  bgcolor: 'var(--bg-secondary)',
                  border: '1px solid rgba(var(--color-text-base), 0.1)',
                }}
              >
                <SearchIcon sx={{ fontSize: 18, color: 'var(--text-secondary)' }} />
                <InputBase
                  placeholder="Search by meaning…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') void runSearch();
                  }}
                  sx={{ flex: 1, fontSize: '0.82rem' }}
                />
              </Box>
              <Button
                variant="contained"
                size="small"
                onClick={() => void runSearch()}
                disabled={searching || !query.trim()}
                startIcon={searching ? <CircularProgress size={14} /> : <SearchIcon />}
                sx={{ textTransform: 'none' }}
              >
                Search
              </Button>
            </Box>
            {hits && hits.length === 0 && (
              <Typography sx={{ fontSize: '0.74rem', color: 'var(--text-secondary)', mt: 1 }}>
                No matches.
              </Typography>
            )}
            {hits &&
              hits.map((h, i) => (
                <Box
                  key={i}
                  sx={{
                    mt: 1,
                    p: 1.25,
                    borderRadius: 1.5,
                    bgcolor: 'var(--bg-secondary)',
                    border: '1px solid rgba(var(--color-text-base), 0.08)',
                  }}
                >
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <Chip label={h.key} size="small" sx={{ height: 18, fontSize: '0.6rem' }} />
                    <Box sx={{ flex: 1 }} />
                    <Typography sx={{ fontSize: '0.64rem', fontWeight: 700, color: SCROLL_BRAND }}>
                      {h.score.toFixed(3)}
                    </Typography>
                  </Box>
                  <Typography sx={{ fontSize: '0.78rem', mt: 0.5, whiteSpace: 'pre-wrap' }}>
                    {h.text}
                  </Typography>
                </Box>
              ))}
          </Box>
        )}

        {/* Body / description */}
        {bodyLoading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', mt: 4 }}>
            <CircularProgress size={22} />
          </Box>
        ) : body.trim() ? (
          <Box sx={{ maxWidth: 820 }}>
            <MarkdownRenderer content={body} showToc={false} />
          </Box>
        ) : (
          <Typography sx={{ fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
            {meta
              ? 'No description stored.'
              : 'Full text is stored as vectors — use the search box above to query it.'}
          </Typography>
        )}
      </Box>
    </Box>
  );
}
