/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useState } from 'react';

import { Box, Button, CircularProgress, Typography } from '@mui/material';

import { ensurePickerAboveDialogs, loadGooglePicker } from './googlePicker';

const BRAND = '#ff6f4d';

interface Props {
  /** live Google OAuth access token (drive.readonly scope) from the connected account */
  accessToken: string;
  /** GCP API key with the Picker API enabled */
  apiKey: string;
  /** current value: comma-separated file/folder IDs (same shape the operator expects) */
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  required?: boolean;
  foldersOnly?: boolean;
  multiple?: boolean;
  label?: string;
  onPickNames?: (names: string[]) => void;
}

/** "Choose files or folders" — opens Google's native Drive picker (multi-select, files and
 *  folders both selectable in the same view) and stores the picked IDs as the same
 *  comma-separated string the Drive operator already parses. */
export default function GoogleDrivePickerButton({
  accessToken, apiKey, value, onChange, disabled, required,
  foldersOnly = false, multiple = true, label, onPickNames,
}: Props) {
  const [names, setNames] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const open = useCallback(async () => {
    setError('');
    setBusy(true);
    try {
      await loadGooglePicker();
      ensurePickerAboveDialogs();
      const view = foldersOnly
        ? new google.picker.DocsView(google.picker.ViewId.FOLDERS).setSelectFolderEnabled(true)
        : new google.picker.DocsView(google.picker.ViewId.DOCS)
            .setSelectFolderEnabled(true)
            .setIncludeFolders(true);
      let builder = new google.picker.PickerBuilder()
        .addView(view)
        .setOAuthToken(accessToken)
        .setDeveloperKey(apiKey)
        .setCallback((data) => {
          if (data.action === google.picker.Action.PICKED && data.docs?.length) {
            onChange(data.docs.map((d) => d.id).join(','));
            const picked = data.docs.map((d) => d.name);
            setNames(picked);
            onPickNames?.(picked);
          }
        });
      if (multiple) {
        builder = builder.enableFeature(google.picker.Feature.MULTISELECT_ENABLED);
      }
      const picker = builder.build();
      picker.setVisible(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not open the Drive picker.');
    } finally {
      setBusy(false);
    }
  }, [accessToken, apiKey, onChange, foldersOnly, multiple, onPickNames]);

  const count = value ? value.split(',').filter(Boolean).length : 0;
  const summary = names.length
    ? names.slice(0, 2).join(', ') + (names.length > 2 ? `, +${names.length - 2} more` : '')
    : count > 0
      ? `${count} item${count === 1 ? '' : 's'} selected`
      : '';

  return (
    <Box sx={{ mb: 2 }}>
      <Button
        variant={count > 0 ? 'outlined' : 'contained'}
        onClick={() => void open()}
        disabled={disabled || busy}
        startIcon={busy ? <CircularProgress size={14} /> : undefined}
        sx={{
          textTransform: 'none',
          ...(count > 0
            ? { color: BRAND, borderColor: BRAND }
            : { bgcolor: BRAND, '&:hover': { bgcolor: '#e15a3a' } }),
        }}
      >
        {count > 0 ? 'Change selection' : `${label ?? 'Choose files or folders'}${required ? ' *' : ''}`}
      </Button>
      {summary && (
        <Typography sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)', mt: 0.5, ml: 0.25 }}>
          {summary}
        </Typography>
      )}
      {error && (
        <Typography sx={{ fontSize: '0.72rem', color: '#dc2626', mt: 0.5, ml: 0.25 }}>{error}</Typography>
      )}
    </Box>
  );
}
