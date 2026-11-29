/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { type ReactNode, useState } from 'react';

import { Box, Button, Typography } from '@mui/material';

import OrbitMark from '@/components/ui/OrbitMark';
import { FONT_FAMILIES } from '@/constants';

// Graph paper: the one place the science theme shows a texture.
export const GRAPH_PAPER_SX = {
  bgcolor: 'var(--bg-primary)',
  backgroundImage:
    'linear-gradient(rgba(var(--color-text-base), 0.05) 1px, transparent 1px), linear-gradient(90deg, rgba(var(--color-text-base), 0.05) 1px, transparent 1px)',
  backgroundSize: '24px 24px',
};

/**
 * The full-page frame shared by the 404 and the error page: graph paper, the
 * orbit mark, a big glyph, a plain title and message first, one quiet science
 * line second, actions, and the error code in mono.
 */
export default function NuggetPage({
  glyph,
  title,
  message,
  science,
  code,
  actions,
  details,
}: {
  glyph: string;
  title: string;
  message: string;
  science: string;
  code: string;
  actions: ReactNode;
  details?: string;
}) {
  const [showDetails, setShowDetails] = useState(false);
  return (
    <Box
      sx={{
        ...GRAPH_PAPER_SX,
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        px: 2,
        color: 'var(--text-primary)',
      }}
    >
      <Box sx={{ maxWidth: 520, width: '100%', textAlign: 'center' }}>
        <Box
          sx={{ display: 'flex', justifyContent: 'center', color: 'var(--text-secondary)', mb: 2 }}
        >
          <OrbitMark size={88} animate />
        </Box>
        <Typography
          sx={{
            fontFamily: FONT_FAMILIES.BRAND,
            fontWeight: 700,
            fontSize: '4rem',
            lineHeight: 1,
            letterSpacing: '-0.04em',
            mb: 1.5,
          }}
        >
          {glyph}
        </Typography>
        <Typography sx={{ fontSize: '1.15rem', fontWeight: 600, mb: 0.75 }}>{title}</Typography>
        <Typography sx={{ fontSize: '0.9rem', color: 'var(--text-secondary)', mb: 0.75 }}>
          {message}
        </Typography>
        <Typography
          sx={{ fontSize: '0.8rem', fontStyle: 'italic', color: 'var(--text-dim)', mb: 3 }}
        >
          {science}
        </Typography>
        <Box sx={{ display: 'flex', gap: 1, justifyContent: 'center', mb: 3 }}>{actions}</Box>
        {details && (
          <Box sx={{ textAlign: 'left', mb: 2 }}>
            <Button
              size="small"
              onClick={() => setShowDetails((v) => !v)}
              sx={{ textTransform: 'none', color: 'var(--text-secondary)', fontSize: '0.75rem' }}
            >
              {showDetails ? 'Hide details' : 'Show details'}
            </Button>
            {showDetails && (
              <Box
                component="pre"
                sx={{
                  m: 0,
                  mt: 1,
                  p: 1.5,
                  maxHeight: 240,
                  overflow: 'auto',
                  fontFamily: 'var(--font-mono)',
                  fontSize: '0.72rem',
                  lineHeight: 1.5,
                  whiteSpace: 'pre-wrap',
                  color: 'var(--text-secondary)',
                  bgcolor: 'var(--bg-secondary)',
                  border: '1px solid var(--border)',
                  borderRadius: 1,
                }}
              >
                {details}
              </Box>
            )}
          </Box>
        )}
        <Typography
          sx={{
            fontFamily: 'var(--font-mono)',
            fontSize: '0.7rem',
            letterSpacing: '0.08em',
            color: 'var(--text-dim)',
          }}
        >
          {code}
        </Typography>
      </Box>
    </Box>
  );
}
