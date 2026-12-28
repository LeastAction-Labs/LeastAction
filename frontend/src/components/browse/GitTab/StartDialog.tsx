/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';

import {
  Autocomplete,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  TextField,
} from '@mui/material';

import { getConnectionNames, getRunStatusActions, startStage } from '@/services/staging.service';

import { Notice } from './parts';
import type { StageDetails, StageName } from './types';

interface Props {
  projectLaui: string;
  stage: StageName;
  /** The other stage, to fill in what both share. */
  other: StageDetails | null;
  onClose: () => void;
  onStarted: (warnings: string[]) => void;
}

export default function StartDialog({ projectLaui, stage, other, onClose, onStarted }: Props) {
  const [values, setValues] = useState({
    repoUrl: other?.settings?.repo_url ?? '',
    branch: stage,
    folder: other?.settings?.folder_path ?? 'validations',
    git: '',
    warehouse: '',
    runAction: '',
    runConnection: '',
  });
  const [connections, setConnections] = useState<string[]>([]);
  const [actions, setActions] = useState<string[]>([]);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    Promise.all([getConnectionNames(), getRunStatusActions()])
      .then(([foundConnections, foundActions]) => {
        setConnections(foundConnections);
        setActions(foundActions);
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  const set = (key: keyof typeof values) => (value: string) =>
    setValues((current) => ({ ...current, [key]: value }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      const result = await startStage(projectLaui, stage, {
        git: {
          repo_url: values.repoUrl.trim(),
          branch: values.branch.trim(),
          folder_path: values.folder.trim(),
          connection: values.git,
          connections: { warehouse: values.warehouse },
        },
        run_status: { action: values.runAction, connection: values.runConnection },
      });
      if (result.error) setError(result.error);
      else onStarted(result.warnings ?? []);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The stage could not be started');
    } finally {
      setSaving(false);
    }
  };

  const text = (key: 'repoUrl' | 'branch' | 'folder', label: string, help = '') => (
    <TextField
      size="small"
      label={label}
      value={values[key]}
      required={key === 'repoUrl' || key === 'branch'}
      helperText={help}
      onChange={(event) => set(key)(event.target.value)}
    />
  );
  const choice = (
    key: 'git' | 'warehouse' | 'runAction' | 'runConnection',
    options: string[],
    label: string,
    help: string,
  ) => (
    <Autocomplete
      size="small"
      options={options}
      value={values[key] || null}
      onChange={(_, value) => set(key)(value ?? '')}
      renderInput={(params) => (
        <TextField {...params} label={label} required={key === 'git'} helperText={help} />
      )}
    />
  );

  return (
    <Dialog open onClose={saving ? undefined : onClose} fullWidth maxWidth="sm">
      <form onSubmit={(event) => void submit(event)}>
        <DialogTitle>Start {stage}</DialogTitle>
        <DialogContent>
          <Box sx={{ display: 'grid', gap: 2, pt: 1 }}>
            {error && <Notice tone="bad">{error}</Notice>}
            {text('repoUrl', 'Repository URL', 'For example https://github.com/org/repo.git')}
            {text('branch', 'Branch')}
            {text('folder', 'Validations folder', 'Each file in it becomes a validation task.')}
            {choice('git', connections, 'Git connection', 'Needs read access to the repository.')}
            {choice(
              'runAction',
              actions,
              'Run status action',
              'Reports the runs of your pipeline. Leave empty if there is none for your service.',
            )}
            {values.runAction &&
              choice(
                'runConnection',
                connections,
                'Run status connection',
                `Used by that action for ${stage}.`,
              )}
            {choice(
              'warehouse',
              connections,
              'Warehouse connection',
              'Validations use it as "warehouse", so the same file works for beta and prod.',
            )}
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button type="submit" variant="contained" disabled={saving || !values.git}>
            {saving ? 'Starting…' : `Start ${stage}`}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
