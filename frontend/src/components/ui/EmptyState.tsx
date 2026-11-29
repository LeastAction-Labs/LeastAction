/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { Box, Typography } from '@mui/material';

import OrbitMark from './OrbitMark';

type EmptyStateProps = {
  /** What is empty, in plain words ("No items found"). */
  message: string;
  /** What to do about it, shown smaller underneath. */
  hint?: string;
};

/** An empty panel, the same everywhere: the orbit mark, the message, an optional hint. */
export default function EmptyState({ message, hint }: EmptyStateProps) {
  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        gap: 0.75,
        py: 4,
        px: 2,
        textAlign: 'center',
        color: 'var(--text-secondary)',
      }}
    >
      <OrbitMark size={36} />
      <Typography sx={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
        {message}
      </Typography>
      {hint && (
        <Typography sx={{ fontSize: '0.75rem', color: 'var(--text-dim)', maxWidth: 360 }}>
          {hint}
        </Typography>
      )}
    </Box>
  );
}
