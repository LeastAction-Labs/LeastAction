/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useState } from 'react';

import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import DescriptionOutlinedIcon from '@mui/icons-material/DescriptionOutlined';
import UploadFileOutlinedIcon from '@mui/icons-material/UploadFileOutlined';
import {
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  TextField,
  Typography,
} from '@mui/material';

import { useGlobal } from '@/contexts/GlobalContext';
import {
  deleteDocTemplate,
  listDocTemplates,
  uploadDocTemplate,
  type DocTemplate,
} from '@/services/am.service';

interface Props {
  open: boolean;
  onClose: () => void;
  /** Fired after a template is added/removed so callers can refresh their list. */
  onChanged?: () => void;
}

/**
 * Manage firm-letterhead .docx templates used by the reply document generator.
 * Upload a .docx, name it, and it becomes selectable in the doc editor's
 * "use my template" option. Modeled on UploadDocsDialog.
 */
export default function DocTemplateDialog({ open, onClose, onChanged }: Props) {
  const { accountLaui, projectLauis } = useGlobal();
  const projectLaui =
    projectLauis[0] || (JSON.parse(localStorage.getItem('la_project_lauis') || '[]')[0] ?? '');

  const [name, setName] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [templates, setTemplates] = useState<DocTemplate[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setTemplates(await listDocTemplates());
    } catch {
      setTemplates([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    setName('');
    setFile(null);
    setError('');
    void refresh();
  }, [open, refresh]);

  const upload = useCallback(async () => {
    setError('');
    if (!name.trim()) return setError('Give the template a name.');
    if (!file) return setError('Choose a .docx file.');
    if (!projectLaui || !accountLaui) return setError('No project/account context available.');
    setBusy(true);
    try {
      await uploadDocTemplate(file, name.trim(), projectLaui, String(accountLaui));
      setName('');
      setFile(null);
      await refresh();
      onChanged?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Upload failed.');
    } finally {
      setBusy(false);
    }
  }, [name, file, projectLaui, accountLaui, refresh, onChanged]);

  const remove = useCallback(
    async (laui: string) => {
      setBusy(true);
      try {
        await deleteDocTemplate(laui);
        await refresh();
        onChanged?.();
      } finally {
        setBusy(false);
      }
    },
    [refresh, onChanged],
  );

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
        <DescriptionOutlinedIcon sx={{ fontSize: 20, color: 'var(--accent, #7c3aed)' }} />
        Letterhead templates
      </DialogTitle>
      <DialogContent>
        <Typography sx={{ fontSize: '0.8rem', color: 'var(--text-secondary)', mb: 2 }}>
          Upload a Word (.docx) letterhead. When you prepare a document to attach to an email
          reply, you can start it from one of these templates instead of a plain page.
        </Typography>

        <TextField
          label="Template name"
          size="small"
          fullWidth
          value={name}
          onChange={(e) => setName(e.target.value)}
          sx={{ mb: 2 }}
        />

        <Button
          component="label"
          variant="outlined"
          startIcon={<UploadFileOutlinedIcon />}
          sx={{ textTransform: 'none', mb: 1 }}
        >
          {file ? file.name : 'Choose .docx'}
          <input
            type="file"
            hidden
            accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </Button>

        {error && (
          <Typography sx={{ fontSize: '0.8rem', color: '#dc2626', mt: 1 }}>{error}</Typography>
        )}

        <Box sx={{ mt: 2.5 }}>
          <Typography
            sx={{
              fontSize: '0.72rem',
              fontWeight: 700,
              color: 'var(--text-secondary)',
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
              mb: 1,
            }}
          >
            Saved templates
          </Typography>
          {loading ? (
            <CircularProgress size={18} />
          ) : templates.length === 0 ? (
            <Typography sx={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
              No templates yet.
            </Typography>
          ) : (
            templates.map((t) => (
              <Box
                key={t.laui}
                sx={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 1,
                  py: 0.5,
                  borderBottom: '1px solid rgba(var(--color-text-base), 0.05)',
                }}
              >
                <DescriptionOutlinedIcon sx={{ fontSize: 16, color: 'var(--text-secondary)' }} />
                <Typography sx={{ fontSize: '0.82rem', flex: 1 }}>{t.name}</Typography>
                <IconButton size="small" disabled={busy} onClick={() => void remove(t.laui)}>
                  <DeleteOutlineIcon sx={{ fontSize: 16 }} />
                </IconButton>
              </Box>
            ))
          )}
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} sx={{ textTransform: 'none' }}>
          Close
        </Button>
        <Button
          variant="contained"
          onClick={() => void upload()}
          disabled={busy}
          startIcon={busy ? <CircularProgress size={14} /> : <UploadFileOutlinedIcon />}
          sx={{ textTransform: 'none' }}
        >
          {busy ? 'Uploading…' : 'Upload template'}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
