/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useMemo, useState } from 'react';

import { Box, Button } from '@mui/material';

import { formatDateTimeInline } from '@/utils/timeFormat';

import { itemUrl, reportUrl } from './RunOutput';
import type { Tone } from './logic';
import { Muted, Status, buttonSx, duration, linkSx, tableSx } from './parts';
import { STAGES } from './types';
import type { RunDetails } from './types';

const STATES: Record<string, [string, Tone]> = {
  success: ['Passed', 'good'],
  running: ['Running', 'busy'],
  error: ['Failed', 'bad'],
  fail: ['Failed', 'bad'],
  timeout: ['Timed out', 'bad'],
  cancelled: ['Cancelled', 'idle'],
};
const PAGE = 25;

/** Every recent validation run of both stages, whichever commit it belongs to. */
export default function AllRuns({ details }: { details: RunDetails }) {
  const [shown, setShown] = useState(PAGE);
  const runs = useMemo(
    () =>
      STAGES.flatMap((stage) =>
        details.stages[stage].validations.flatMap((validation) =>
          validation.runs.map((run) => ({ stage, validation, run })),
        ),
      ).sort((a, b) => (b.run.start ?? '').localeCompare(a.run.start ?? '')),
    [details],
  );
  if (!runs.length) return <Muted>No validation has run yet.</Muted>;
  return (
    <Box sx={{ overflowX: 'auto' }}>
      <Box component="table" sx={tableSx}>
        <thead>
          <tr>
            {['Validation', 'Stage', 'Date', 'Started', 'Duration', 'Status', 'Message'].map(
              (h) => (
                <th key={h} scope="col">
                  {h}
                </th>
              ),
            )}
            <th scope="col">Report</th>
          </tr>
        </thead>
        <tbody>
          {runs.slice(0, shown).map(({ stage, validation, run }) => (
            <tr key={`${validation.task_laui}/${run.session_id}/${run.start}`}>
              <td>
                <Box
                  component="a"
                  href={itemUrl('task', validation.name, validation.task_laui)}
                  sx={linkSx}
                >
                  {validation.name}
                </Box>
                {validation.removed && <Muted>File deleted from Git</Muted>}
              </td>
              <td>{stage === 'beta' ? 'Beta' : 'Prod'}</td>
              <td>{run.logical_date?.slice(0, 10) ?? '—'}</td>
              <td>{formatDateTimeInline(run.start)}</td>
              <td>{duration(run.duration)}</td>
              <td>
                <Status label={STATES[run.state] ?? ['Unknown', 'idle']} />
              </td>
              <td>
                <Muted>{run.error ?? run.message ?? '—'}</Muted>
              </td>
              <td>
                {run.report_laui ? (
                  <Box
                    component="a"
                    href={reportUrl(run.report_laui)}
                    target="_blank"
                    rel="noopener noreferrer"
                    sx={linkSx}
                  >
                    Report
                  </Box>
                ) : (
                  '—'
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </Box>
      {runs.length > shown && (
        <Button sx={{ ...buttonSx, mt: 1 }} onClick={() => setShown(shown + PAGE)}>
          Show {Math.min(PAGE, runs.length - shown)} more
        </Button>
      )}
    </Box>
  );
}
