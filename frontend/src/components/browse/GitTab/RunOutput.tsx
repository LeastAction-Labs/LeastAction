/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { Box } from '@mui/material';

import { FONT_FAMILIES, FONT_SIZES } from '@/constants';

import type { Tone } from './logic';
import { Muted, Status, linkSx, tableSx } from './parts';
import type { Check, ValidationRun } from './types';

const CHECK_LABEL: Record<Check['status'], [string, Tone]> = {
  passed: ['Passed', 'good'],
  warning: ['Warning', 'busy'],
  failed: ['Failed', 'bad'],
  skipped: ['Skipped', 'idle'],
};

export const reportUrl = (laui: string) => `/explore?report=${encodeURIComponent(laui)}`;
// The browse page ignores a link without the item's type.
export const itemUrl = (itemtype: string, itemname: string, laui: string) =>
  `/path?${new URLSearchParams({ itemtype, itemname, laui })}`;

/** What a validation returned: the output format, or its raw output when it uses another one. */
export default function RunOutput({ run }: { run: ValidationRun }) {
  const links = [
    ...(run.report_laui ? [{ label: 'Report', url: reportUrl(run.report_laui) }] : []),
    ...run.links,
  ];
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
      {run.message && <Box>{run.message}</Box>}
      {run.error && <Box sx={{ color: '#dc2626', overflowWrap: 'anywhere' }}>{run.error}</Box>}
      {run.checks.length > 0 && (
        <Box component="table" sx={tableSx}>
          <thead>
            <tr>
              <th scope="col">Check</th>
              <th scope="col">Result</th>
              <th scope="col">Value</th>
              <th scope="col">Expected</th>
            </tr>
          </thead>
          <tbody>
            {run.checks.map((check, index) => (
              <tr key={index}>
                <td>{check.name}</td>
                <td>
                  <Status label={CHECK_LABEL[check.status]} />
                </td>
                <td>
                  <Muted>{check.value ?? '—'}</Muted>
                </td>
                <td>
                  <Muted>{check.expected ?? '—'}</Muted>
                </td>
              </tr>
            ))}
          </tbody>
        </Box>
      )}
      {run.raw && (
        <Box
          component="pre"
          sx={{
            m: 0,
            fontFamily: FONT_FAMILIES.MONOSPACE,
            fontSize: FONT_SIZES.XS,
            whiteSpace: 'pre-wrap',
            overflowWrap: 'anywhere',
          }}
        >
          {run.raw}
        </Box>
      )}
      {links.length > 0 && (
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2 }}>
          {links.map((link) => (
            <Box
              key={link.url}
              component="a"
              href={link.url}
              target="_blank"
              rel="noopener noreferrer"
              sx={linkSx}
            >
              {link.label}
            </Box>
          ))}
        </Box>
      )}
    </Box>
  );
}
