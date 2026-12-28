/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import type { ReactNode } from 'react';

import { Box } from '@mui/material';

import { FONT_FAMILIES, FONT_SIZES, FONT_WEIGHTS } from '@/constants';

import type { Tone } from './logic';

// Shape and text carry the status too, so color is never the only sign.
const TONES: Record<Tone, { color: string; mark: string }> = {
  good: { color: '#16a34a', mark: '●' },
  bad: { color: '#dc2626', mark: '▲' },
  busy: { color: '#d97706', mark: '◐' },
  idle: { color: 'var(--text-secondary)', mark: '○' },
};

export function Status({ label: [text, tone] }: { label: [string, Tone] }) {
  return (
    <Box
      component="span"
      sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, whiteSpace: 'nowrap' }}
    >
      <Box component="span" aria-hidden sx={{ color: TONES[tone].color, fontSize: '10px' }}>
        {TONES[tone].mark}
      </Box>
      <span>{text}</span>
    </Box>
  );
}

export function Muted({ children }: { children: ReactNode }) {
  return (
    <Box sx={{ color: 'var(--text-secondary)', fontSize: FONT_SIZES.XS, overflowWrap: 'anywhere' }}>
      {children}
    </Box>
  );
}

export function Sha({ children }: { children: string }) {
  return (
    <Box component="code" sx={{ fontFamily: FONT_FAMILIES.MONOSPACE, fontSize: FONT_SIZES.XS }}>
      {children.slice(0, 7)}
    </Box>
  );
}

export function Notice({ tone, children }: { tone: 'bad' | 'busy'; children: ReactNode }) {
  return (
    <Box
      role={tone === 'bad' ? 'alert' : 'status'}
      sx={{
        borderLeft: `3px solid ${TONES[tone].color}`,
        bgcolor: 'var(--bg-secondary)',
        color: 'var(--text-primary)',
        fontSize: FONT_SIZES.SM,
        px: 1.5,
        py: 1,
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: 1,
        overflowWrap: 'anywhere',
      }}
    >
      {children}
    </Box>
  );
}

export const tableSx = {
  width: '100%',
  borderCollapse: 'collapse',
  fontSize: FONT_SIZES.SM,
  color: 'var(--text-primary)',
  '& th': {
    textAlign: 'left',
    fontWeight: FONT_WEIGHTS.WEIGHT_600,
    fontSize: FONT_SIZES.XS,
    color: 'var(--text-secondary)',
    whiteSpace: 'nowrap',
  },
  '& th, & td': {
    px: 1.25,
    py: 1,
    borderBottom: '1px solid var(--border)',
    verticalAlign: 'top',
  },
} as const;

export const buttonSx = {
  textTransform: 'none',
  fontSize: FONT_SIZES.XS,
  py: 0.25,
  px: 1.25,
  color: 'var(--text-primary)',
  borderColor: 'var(--border)',
  whiteSpace: 'nowrap',
  '&:hover': { borderColor: 'var(--accent)', bgcolor: 'transparent' },
} as const;

export const linkSx = {
  color: 'var(--accent)',
  textDecoration: 'none',
  '&:hover, &:focus-visible': { textDecoration: 'underline' },
} as const;

export function duration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return '—';
  const total = Math.round(seconds);
  if (total < 60) return `${total}s`;
  const minutes = Math.floor(total / 60);
  return minutes < 60
    ? `${minutes}m ${total % 60}s`
    : `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

export function between(start: string | null, end: string | null): string {
  if (!start) return '—';
  return duration(((end ? Date.parse(end) : Date.now()) - Date.parse(start)) / 1000);
}
