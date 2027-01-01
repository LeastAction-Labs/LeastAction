/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useState } from 'react';

import PsychologyOutlinedIcon from '@mui/icons-material/PsychologyOutlined';
import UploadFileOutlinedIcon from '@mui/icons-material/UploadFileOutlined';
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material';

import { type IngestMode, ingestWikiFiles } from '@/services/am.service';
import { searchCatalogItems } from '@/services/catalog.service';

import TagsInput from './TagsInput';

interface ConnOption {
  laui: string;
  name: string;
}

interface Props {
  open: boolean;
  onClose: () => void;
  /** Fired after a successful ingest (so the feed can refresh). */
  onCreated?: (wikiLaui?: string) => void;
}

/**
 * Upload documents → a knowledge doc_wiki, with no task involved. Posts the raw
 * files (.docx / .pdf / .md / .txt) to the ingest endpoint, which extracts their
 * text server-side. Two modes: **Knowledge (full)** chunks + embeds the content
 * into a Qdrant collection (searchable via search_wiki), **Metadata** stores only
 * a semantic description (no vectors). Lets you seed the RAG path from the UI.
 */
export default function UploadDocsDialog({ open, onClose, onCreated }: Props) {
  const [name, setName] = useState('');
  const [conns, setConns] = useState<ConnOption[]>([]);
  const [connLaui, setConnLaui] = useState('');
  const [teams, setTeams] = useState<ConnOption[]>([]);
  const [teamLaui, setTeamLaui] = useState('');
  const [mode, setMode] = useState<IngestMode>('full');
  const [tags, setTags] = useState<string[]>([]);
  const [files, setFiles] = useState<File[]>([]);
  const [pasted, setPasted] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState('');

  useEffect(() => {
    if (!open) return;
    setName('');
    setMode('full');
    setTags([]);
    setFiles([]);
    setPasted('');
    setError('');
    setDone('');
    void (async () => {
      try {
        // `connection.qdrant` specifically, not every `connection*`. Matching the
        // base type and then guessing by a /qdrant/i test over connection NAMES
        // meant a workspace whose vector store was named anything else fell back
        // to `items[0]` — an Anthropic key handed to the Qdrant client. The server
        // resolves this too when nothing is passed (`_resolve_vector_connection`);
        // this picker only exists to OVERRIDE that choice.
        const [connRes, teamRes] = await Promise.all([
          searchCatalogItems('connection.qdrant', false, { perPage: 200, projection: ['name'] }),
          searchCatalogItems('folder.agent_team', false, { perPage: 200, projection: ['name'] }),
        ]);
        const items = (connRes?.items ?? []) as ConnOption[];
        setConns(items);
        setConnLaui(items[0]?.laui ?? '');
        const ts = (teamRes?.items ?? []) as ConnOption[];
        setTeams(ts);
        setTeamLaui(ts[0]?.laui ?? '');
      } catch {
        setConns([]);
        setTeams([]);
      }
    })();
  }, [open]);

  const create = useCallback(async () => {
    setError('');
    setDone('');
    if (!name.trim()) return setError('Give the knowledge base a name.');
    if (mode === 'full' && !connLaui)
      return setError('Full-text ingest needs a vector store (Qdrant connection).');
    if (files.length === 0 && !pasted.trim())
      return setError('Add at least one file or paste some text.');
    setBusy(true);
    try {
      const res = await ingestWikiFiles({
        name: name.trim(),
        files,
        pasted: pasted.trim() || undefined,
        connection_laui: mode === 'full' ? connLaui : connLaui || undefined,
        team_laui: teamLaui || undefined,
        mode,
        tags,
      });
      if (res.error) {
        setError(res.error);
      } else if (mode === 'metadata') {
        setDone(
          `Filed "${name}" in Metadata — ${res.doc_count} doc(s), description only (no vectors).`,
        );
        onCreated?.(res.wiki_laui);
      } else {
        setDone(
          `Created "${name}" in Knowledge — ${res.doc_count} doc(s), ${res.chunk_count} chunks vectorized.`,
        );
        onCreated?.(res.wiki_laui);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Upload failed.');
    } finally {
      setBusy(false);
    }
  }, [name, mode, connLaui, teamLaui, tags, files, pasted, onCreated]);

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
        <UploadFileOutlinedIcon sx={{ fontSize: 20, color: 'var(--accent, #7c3aed)' }} />
        Add a document
      </DialogTitle>
      <DialogContent>
        <Typography sx={{ fontSize: '0.8rem', color: 'var(--text-secondary)', mb: 2 }}>
          Upload <b>.docx, .pdf, .md</b> or <b>.txt</b> — the text is extracted for you. Choose how
          it's stored below; a knowledge doc_wiki is created, no task needed.
        </Typography>

        {/* Storage mode: full vectors vs metadata-only */}
        <ToggleButtonGroup
          exclusive
          fullWidth
          size="small"
          value={mode}
          onChange={(_, v) => v && setMode(v as IngestMode)}
          sx={{
            mb: 0.75,
            '& .MuiToggleButton-root.Mui-selected': {
              color: '#fff',
              bgcolor: 'var(--accent, #7c3aed)',
              '&:hover': { bgcolor: '#6d28d9' },
            },
          }}
        >
          <ToggleButton value="full" sx={{ textTransform: 'none', gap: 0.75 }}>
            <UploadFileOutlinedIcon sx={{ fontSize: 18 }} /> Knowledge (full)
          </ToggleButton>
          <ToggleButton value="metadata" sx={{ textTransform: 'none', gap: 0.75 }}>
            <PsychologyOutlinedIcon sx={{ fontSize: 18 }} /> Metadata only
          </ToggleButton>
        </ToggleButtonGroup>
        <Typography sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)', mb: 2 }}>
          {mode === 'full'
            ? 'Full text is chunked + embedded into your vector store — searchable via search_wiki. Filed under Knowledge.'
            : 'Stores only a semantic description (no vectors, no full-text copy). Filed under Metadata.'}
        </Typography>

        <TextField
          label="Knowledge base name"
          size="small"
          fullWidth
          value={name}
          onChange={(e) => setName(e.target.value)}
          sx={{ mb: 2 }}
        />

        <TextField
          select
          label="Team (where it's filed)"
          size="small"
          fullWidth
          value={teamLaui}
          onChange={(e) => setTeamLaui(e.target.value)}
          sx={{ mb: 2 }}
          helperText={`Lands in this team's ${mode === 'full' ? 'Knowledge' : 'Metadata'} folder`}
        >
          {teams.map((t) => (
            <MenuItem key={t.laui} value={t.laui}>
              {t.name}
            </MenuItem>
          ))}
        </TextField>

        <Box sx={{ mb: 2 }}>
          <TagsInput
            value={tags}
            onChange={setTags}
            label="Tags"
            helperText="Type a tag and press Enter to add it — browse it later under the Document tab's Tags view."
          />
        </Box>

        {mode === 'full' && (
          <TextField
            select
            label="Vector store (connection)"
            size="small"
            fullWidth
            value={connLaui}
            onChange={(e) => setConnLaui(e.target.value)}
            sx={{ mb: 2 }}
          >
            {conns.map((c) => (
              <MenuItem key={c.laui} value={c.laui}>
                {c.name}
              </MenuItem>
            ))}
          </TextField>
        )}

        <Button
          component="label"
          variant="outlined"
          startIcon={<UploadFileOutlinedIcon />}
          sx={{ textTransform: 'none', mb: 1 }}
        >
          Choose files
          <input
            type="file"
            hidden
            multiple
            accept=".txt,.md,.markdown,.json,.csv,.log,.text,.docx,.pdf"
            onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
          />
        </Button>
        {files.length > 0 && (
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, mb: 1.5 }}>
            {files.map((f) => (
              <Chip
                key={f.name}
                label={f.name}
                size="small"
                onDelete={() => setFiles((fs) => fs.filter((x) => x !== f))}
              />
            ))}
          </Box>
        )}

        <TextField
          label="…or paste text"
          size="small"
          fullWidth
          multiline
          minRows={3}
          value={pasted}
          onChange={(e) => setPasted(e.target.value)}
          sx={{ mt: 1 }}
        />

        {error && (
          <Typography sx={{ fontSize: '0.8rem', color: '#dc2626', mt: 1.5 }}>{error}</Typography>
        )}
        {done && (
          <Typography sx={{ fontSize: '0.8rem', color: '#16a34a', mt: 1.5 }}>{done}</Typography>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} sx={{ textTransform: 'none' }}>
          {done ? 'Close' : 'Cancel'}
        </Button>
        <Button
          variant="contained"
          onClick={() => void create()}
          disabled={busy}
          startIcon={busy ? <CircularProgress size={14} /> : undefined}
          sx={{ textTransform: 'none' }}
        >
          {busy
            ? mode === 'full'
              ? 'Vectorizing…'
              : 'Filing…'
            : mode === 'full'
              ? 'Upload & vectorize'
              : 'Upload as metadata'}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
