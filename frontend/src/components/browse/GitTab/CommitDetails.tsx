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

import RunOutput, { itemUrl } from './RunOutput';
import { VALIDATION_LABEL, rerunDate } from './logic';
import type { Row, StageResult, Tone } from './logic';
import { Muted, Status, between, buttonSx, duration, linkSx, tableSx } from './parts';
import type { RunStep, StageName } from './types';

const STEP_TONE: Record<string, Tone> = {
  succeeded: 'good',
  failed: 'bad',
  cancelled: 'bad',
  running: 'busy',
};
const ORDER = ['failed', 'cancelled', 'running', 'skipped', 'pending', 'succeeded'];
const SHOWN_STEPS = 50;

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

function Steps({ steps, label }: { steps: RunStep[]; label: string }) {
  const sorted = [...steps].sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state));
  return (
    <details>
      <summary style={{ cursor: 'pointer' }}>
        {capital(label)} ({steps.length})
      </summary>
      <Box component="table" sx={tableSx}>
        <tbody>
          {sorted.slice(0, SHOWN_STEPS).map((step) => (
            <tr key={step.name}>
              <td>
                {step.name}
                {step.error && <Muted>{step.error}</Muted>}
              </td>
              <td>
                <Status label={[capital(step.state), STEP_TONE[step.state] ?? 'idle']} />
              </td>
              <td>{between(step.start, step.end)}</td>
            </tr>
          ))}
        </tbody>
      </Box>
      {sorted.length > SHOWN_STEPS && (
        <Muted>The other {sorted.length - SHOWN_STEPS} are not shown.</Muted>
      )}
    </details>
  );
}

interface StageProps {
  name: StageName;
  result: StageResult;
  /** What the service calls its steps. */
  stepLabel: string;
  canEdit: boolean;
  busy: boolean;
  onRerun: (taskLaui: string, logicalDate?: string) => void;
}

function StageDetailsPanel({ name, result, stepLabel, canEdit, busy, onRerun }: StageProps) {
  const { run, validations } = result;
  return (
    <Box
      sx={{ flex: '1 1 420px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 1.5 }}
    >
      <Box component="h4" sx={{ m: 0, fontWeight: FONT_WEIGHTS.WEIGHT_600 }}>
        {name === 'beta' ? 'Beta' : 'Prod'}
      </Box>
      {run && (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>
          <Box>
            Run {formatDateTimeInline(run.start)}, {between(run.start, run.end)}
            {!run.scheduled && ', started by hand'}.{' '}
            {run.url && (
              <Box
                component="a"
                href={run.url}
                target="_blank"
                rel="noopener noreferrer"
                sx={linkSx}
              >
                Open run
              </Box>
            )}
          </Box>
          <Steps steps={run.steps} label={stepLabel} />
        </Box>
      )}
      {validations.length === 0 && <Muted>No validations.</Muted>}
      {validations.map(({ validation, status, step, run: found }) => (
        <Box
          key={validation.task_laui}
          sx={{ borderTop: '1px solid var(--border)', pt: 1, display: 'grid', gap: 0.75 }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
            <Box
              component="a"
              href={itemUrl('task', validation.name, validation.task_laui)}
              sx={linkSx}
            >
              {validation.name}
            </Box>
            <Status label={VALIDATION_LABEL[status]} />
            <Box sx={{ flex: 1 }} />
            {canEdit && (
              <Button
                size="small"
                variant="outlined"
                sx={buttonSx}
                disabled={busy || validation.state === 'running'}
                aria-label={`Rerun ${validation.name}`}
                onClick={() => onRerun(validation.task_laui, rerunDate(validation))}
              >
                Rerun
              </Button>
            )}
          </Box>
          <Muted>
            {[
              validation.step && `Waits for ${validation.step}`,
              step?.end && `done ${formatDateTimeInline(step.end)}`,
              found && `ran ${formatDateTimeInline(found.start)}, ${duration(found.duration)}`,
              validation.pending && 'an update waits until the task ends',
            ]
              .filter(Boolean)
              .join(', ')}
          </Muted>
          {step?.error && <Box sx={{ color: '#dc2626' }}>{step.error}</Box>}
          {validation.sync_error && <Box sx={{ color: '#dc2626' }}>{validation.sync_error}</Box>}
          {found && <RunOutput run={found} />}
        </Box>
      ))}
    </Box>
  );
}

interface Props extends Omit<StageProps, 'name' | 'result' | 'stepLabel'> {
  row: Row;
  stepLabels: Record<StageName, string>;
}

export default function CommitDetails({ row, stepLabels, ...rest }: Props) {
  return (
    <Box
      sx={{
        display: 'flex',
        flexWrap: 'wrap',
        gap: 3,
        p: 1.5,
        bgcolor: 'var(--bg-secondary)',
        fontSize: FONT_SIZES.SM,
      }}
    >
      {row.beta && (
        <StageDetailsPanel name="beta" result={row.beta} stepLabel={stepLabels.beta} {...rest} />
      )}
      {row.prod && (
        <StageDetailsPanel name="prod" result={row.prod} stepLabel={stepLabels.prod} {...rest} />
      )}
    </Box>
  );
}
