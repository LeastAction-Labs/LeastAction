/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { Box, Button, Drawer } from '@mui/material';

import { FONT_SIZES, FONT_WEIGHTS } from '@/constants';
import { getPastResults } from '@/services/staging.service';
import { formatDateTimeInline } from '@/utils/timeFormat';

import RunOutput, { itemUrl } from './RunOutput';
import { useLoaded } from './hooks';
import type { Label } from './logic';
import { Muted, Notice, Status, buttonSx, duration, linkSx } from './parts';
import type { ValidationRow } from './types';

const STATES: Record<string, Label> = {
  success: ['Passed', 'good'],
  running: ['Running', 'busy'],
  error: ['Failed', 'bad'],
  fail: ['Failed', 'bad'],
  timeout: ['Timed out', 'bad'],
  cancelled: ['Cancelled', 'idle'],
};

interface Props {
  projectLaui: string;
  validation: ValidationRow;
  version: number;
  onClose: () => void;
}

/** One validation: its checks, its report and what it said before. */
export default function ValidationPanel({ projectLaui, validation, version, onClose }: Props) {
  const { task_laui, name, step, path, pending, frequency, run: current } = validation;
  const { data, error, loading } = useLoaded(task_laui, version, () =>
    getPastResults(projectLaui, task_laui),
  );
  return (
    <Drawer anchor="right" open onClose={onClose}>
      <Box
        role="dialog"
        aria-label={name}
        sx={{
          width: 'min(560px, 92vw)',
          p: 2,
          display: 'flex',
          flexDirection: 'column',
          gap: 1.5,
          minHeight: '100%',
          bgcolor: 'var(--bg-primary)',
          color: 'var(--text-primary)',
          fontSize: FONT_SIZES.SM,
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
          <Box
            component="h3"
            sx={{
              m: 0,
              flex: 1,
              fontSize: FONT_SIZES.BASE,
              fontWeight: FONT_WEIGHTS.WEIGHT_600,
              overflowWrap: 'anywhere',
            }}
          >
            {name}
          </Box>
          <Button size="small" variant="outlined" sx={buttonSx} onClick={onClose}>
            Close
          </Button>
        </Box>
        <Muted>
          {[
            step && `Runs after ${step}`,
            `schedule ${frequency} UTC`,
            path,
            pending && 'an update waits until the task ends',
          ]
            .filter(Boolean)
            .join(' · ')}
        </Muted>
        <Box component="a" href={itemUrl('task', name, task_laui)} sx={linkSx}>
          Open task
        </Box>
        {error && <Notice tone="bad">{error}</Notice>}
        {loading && !data && <Muted>Loading…</Muted>}
        {data?.runs.length === 0 && <Muted>It has not run yet.</Muted>}
        {data?.runs.map((run, index) => {
          const isCurrent = !!current && run.start === current.start;
          return (
            <Box
              component="details"
              key={`${run.session_id}/${run.start}`}
              open={isCurrent || (!current && index === 0)}
              sx={{ borderTop: '1px solid var(--border)', pt: 1 }}
            >
              <Box component="summary" sx={{ cursor: 'pointer', mb: 1 }}>
                <Status label={STATES[run.state] ?? ['Unknown', 'idle']} />{' '}
                {formatDateTimeInline(run.start)}, {duration(run.duration)}
                {isCurrent && ' · counts for this commit'}
              </Box>
              <RunOutput run={run} />
            </Box>
          );
        })}
      </Box>
    </Drawer>
  );
}
