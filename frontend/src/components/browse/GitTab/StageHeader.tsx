/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { Box, Button } from '@mui/material';

import { FONT_SIZES, FONT_WEIGHTS } from '@/constants';
import { formatDateTimeInline } from '@/utils/timeFormat';

import { itemUrl } from './RunOutput';
import { STAGE_LABEL } from './logic';
import type { Label } from './logic';
import { Muted, Sha, Status, buttonSx, linkSx } from './parts';
import type { StageDetails, StageName } from './types';

function monitorLabel(stage: StageDetails, schedulerRunning: boolean): Label {
  if (!stage.started) return ['Not started', 'idle'];
  if (stage.monitor?.last_error) return ['Monitor failed', 'bad'];
  const state = stage.monitor?.state;
  if (state === 'running') return ['Syncing', 'busy'];
  if (state === 'error' || state === 'fail' || state === 'timeout')
    return ['Monitor failed', 'bad'];
  return schedulerRunning ? ['Watching', 'good'] : ['Paused', 'idle'];
}

interface Props {
  name: StageName;
  stage: StageDetails | null;
  schedulerRunning: boolean;
  canEdit: boolean;
  busy: boolean;
  onStart: () => void;
  onSync: () => void;
}

export default function StageHeader(props: Props) {
  const { name, stage, schedulerRunning, canEdit, busy, onStart, onSync } = props;
  const monitor = stage?.monitor;
  const nextRun = stage?.schedule?.next_run;
  return (
    <Box
      component="section"
      aria-label={`${name} stage`}
      sx={{
        flex: '1 1 320px',
        border: '1px solid var(--border)',
        borderRadius: 1,
        bgcolor: 'var(--bg-secondary)',
        p: 1.5,
        display: 'flex',
        flexDirection: 'column',
        gap: 0.75,
        fontSize: FONT_SIZES.SM,
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
        <Box
          component="h3"
          sx={{ m: 0, fontSize: FONT_SIZES.BASE, fontWeight: FONT_WEIGHTS.WEIGHT_600 }}
        >
          {STAGE_LABEL[name]}
        </Box>
        {stage && <Status label={monitorLabel(stage, schedulerRunning)} />}
        <Box sx={{ flex: 1 }} />
        {canEdit &&
          stage &&
          (stage.started ? (
            <Button size="small" variant="outlined" sx={buttonSx} disabled={busy} onClick={onSync}>
              Sync now
            </Button>
          ) : (
            <Button size="small" variant="outlined" sx={buttonSx} disabled={busy} onClick={onStart}>
              Start
            </Button>
          ))}
      </Box>
      {stage && !stage.started && (
        <Muted>
          Start watches the {name} branch and creates its validation tasks.
          {!canEdit && ' Only people who can edit the project can start it.'}
        </Muted>
      )}
      {stage?.started && (
        <Muted>
          Branch {stage.settings?.branch}
          {monitor?.head && (
            <>
              {' at '}
              <Sha>{monitor.head}</Sha>
            </>
          )}
          {monitor?.last_checked_at
            ? `, last sync ${formatDateTimeInline(monitor.last_checked_at)}`
            : ', not synced yet'}
          {nextRun && `. Next run ${formatDateTimeInline(nextRun)}`}
          {stage.settings && (
            <>
              {'. '}
              <Box
                component="a"
                href={itemUrl('config', `${name}_stage`, stage.settings.config_laui)}
                sx={linkSx}
              >
                Settings
              </Box>
            </>
          )}
        </Muted>
      )}
      {monitor?.last_error && <Box sx={{ color: '#dc2626' }}>{monitor.last_error}</Box>}
      {monitor?.file_errors.map((error) => (
        <Box key={error.path} sx={{ overflowWrap: 'anywhere' }}>
          <Box component="span" sx={{ color: '#dc2626' }}>
            Not synced:
          </Box>{' '}
          {error.path}. {error.error}
        </Box>
      ))}
      {monitor && monitor.file_error_count > monitor.file_errors.length && (
        <Muted>And {monitor.file_error_count - monitor.file_errors.length} more files.</Muted>
      )}
      {stage?.run_error && <Box sx={{ color: '#dc2626' }}>Runs: {stage.run_error}</Box>}
    </Box>
  );
}
