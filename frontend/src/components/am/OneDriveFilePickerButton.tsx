/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useState } from 'react';

import { Box, Button, CircularProgress, Typography } from '@mui/material';

import { mintMicrosoftAccessToken } from '@/services/am.service';

import { openOneDrivePicker } from './oneDrivePicker';

const BRAND = 'var(--accent)';

interface Props {
  /** stored Microsoft refresh token from the connected account (the microsoft_auth field) */
  refreshToken: string;
  /** current value: comma-separated "driveId:itemId" pairs (same shape the operator expects) */
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  required?: boolean;
}

/** "Choose files or folders" — opens the OneDrive File Picker v8 (multi-select) and stores
 *  the picked items as "driveId:itemId" pairs, comma-separated, the same shape the OneDrive
 *  operator already parses. Every token the picker needs (Graph, then a SharePoint-site
 *  token per its `authenticate` command) is minted fresh from the stored refresh token via
 *  the backend, so no client secret or long-lived token touches the browser. */
export default function OneDriveFilePickerButton({
  refreshToken,
  value,
  onChange,
  disabled,
  required,
}: Props) {
  const [names, setNames] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const open = useCallback(async () => {
    setError('');
    setBusy(true);
    try {
      const getAccessToken = async ({
        resource,
        personal,
      }: {
        resource: string;
        personal?: boolean;
      }) => {
        const { access_token } = await mintMicrosoftAccessToken(refreshToken, resource, personal);
        if (!access_token) throw new Error('Could not obtain a Microsoft access token.');
        return access_token;
      };
      const graphToken = await getAccessToken({ resource: 'https://graph.microsoft.com' });
      const items = await openOneDrivePicker({ graphAccessToken: graphToken, getAccessToken });
      if (items.length) {
        onChange(items.map((i) => `${i.driveId}:${i.id}`).join(','));
        setNames(items.map((i) => i.name || i.id));
      }
    } catch (e) {
      if (e instanceof Error && e.message === 'cancelled') return;
      setError(e instanceof Error ? e.message : 'Could not open the OneDrive picker.');
    } finally {
      setBusy(false);
    }
  }, [refreshToken, onChange]);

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
          ...(count > 0 ? { color: BRAND, borderColor: BRAND } : {}),
        }}
      >
        {count > 0 ? 'Change selection' : `Choose files or folders${required ? ' *' : ''}`}
      </Button>
      {summary && (
        <Typography sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)', mt: 0.5, ml: 0.25 }}>
          {summary}
        </Typography>
      )}
      {error && (
        <Typography sx={{ fontSize: '0.72rem', color: '#dc2626', mt: 0.5, ml: 0.25 }}>
          {error}
        </Typography>
      )}
    </Box>
  );
}
