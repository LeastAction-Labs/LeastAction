/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import type { ReactNode } from 'react';

import { Box, Button, InputBase } from '@mui/material';

import { FONT_FAMILIES, FONT_SIZES, FONT_WEIGHTS } from '@/constants';

import { number } from './logic';
import type { Label, Tone } from './logic';

// Shape and text carry the status too, so color is never the only sign.
const TONES: Record<Tone, { color: string; mark: string }> = {
  good: { color: '#16a34a', mark: '●' },
  bad: { color: '#dc2626', mark: '▲' },
  busy: { color: '#d97706', mark: '◐' },
  idle: { color: 'var(--text-secondary)', mark: '○' },
};

export function Status({ label: [text, tone] }: { label: Label }) {
  return (
    <Box component="span" sx={{ whiteSpace: 'nowrap' }}>
      <Box
        component="span"
        aria-hidden
        sx={{ color: TONES[tone].color, fontSize: '10px', mr: 0.75, display: 'inline-block' }}
      >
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

/** A number or name that opens another view. */
export function LinkButton({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <Box
      component="button"
      type="button"
      onClick={onClick}
      sx={{
        p: 0,
        border: 0,
        background: 'none',
        font: 'inherit',
        color: 'var(--text-primary)',
        textAlign: 'left',
        cursor: 'pointer',
        textDecoration: 'underline',
        textDecorationColor: 'var(--border)',
        textUnderlineOffset: '3px',
        '&:hover, &:focus-visible': { color: 'var(--accent)', textDecorationColor: 'currentColor' },
      }}
    >
      {children}
    </Box>
  );
}

interface ChipsProps<State extends string> {
  labels: Record<State, Label>;
  counts: Partial<Record<State, number>>;
  selected: State[];
  onChange: (selected: State[]) => void;
}

/** Filters with their numbers. None selected shows everything. */
export function Chips<State extends string>(props: ChipsProps<State>) {
  const { labels, counts, selected, onChange } = props;
  return (
    <Box role="group" aria-label="Filter" sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
      {(Object.keys(labels) as State[]).map((state) => {
        const on = selected.includes(state);
        return (
          <Button
            key={state}
            size="small"
            variant="outlined"
            aria-pressed={on}
            disabled={!counts[state] && !on}
            onClick={() =>
              onChange(on ? selected.filter((s) => s !== state) : [...selected, state])
            }
            sx={{
              ...buttonSx,
              borderRadius: 4,
              ...(on && { borderColor: 'var(--accent)', bgcolor: 'var(--bg-secondary)' }),
              '&.Mui-disabled': { color: 'var(--text-secondary)', borderColor: 'var(--border)' },
            }}
          >
            <Status
              label={[`${labels[state][0]} ${number(counts[state] ?? 0)}`, labels[state][1]]}
            />
          </Button>
        );
      })}
    </Box>
  );
}

export function Search({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <InputBase
      value={value}
      placeholder="Search"
      type="search"
      inputProps={{ 'aria-label': 'Search' }}
      onChange={(event) => onChange(event.target.value)}
      sx={{ ...fieldSx, width: 200 }}
    />
  );
}

interface SelectProps {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}

export function Select({ label, value, options, onChange }: SelectProps) {
  return (
    <Box
      component="label"
      sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, minWidth: 0 }}
    >
      <Muted>{label}</Muted>
      <Box
        component="select"
        value={value}
        onChange={(event) => onChange((event.target as HTMLSelectElement).value)}
        sx={{ ...fieldSx, maxWidth: 420, minWidth: 0 }}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </Box>
    </Box>
  );
}

interface PagerProps {
  start: number;
  shown: number;
  total: number;
  busy: boolean;
  onPage: (start: number) => void;
}

export const PAGE = 50;

export function Pager({ start, shown, total, busy, onPage }: PagerProps) {
  if (!total) return null;
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
      <Muted>
        {number(start + 1)}–{number(start + shown)} of {number(total)}
      </Muted>
      {total > PAGE && (
        <>
          <Button
            size="small"
            variant="outlined"
            sx={buttonSx}
            disabled={busy || start === 0}
            onClick={() => onPage(Math.max(0, start - PAGE))}
          >
            Previous
          </Button>
          <Button
            size="small"
            variant="outlined"
            sx={buttonSx}
            disabled={busy || start + shown >= total}
            onClick={() => onPage(start + PAGE)}
          >
            Next
          </Button>
        </>
      )}
    </Box>
  );
}

const fieldSx = {
  fontSize: FONT_SIZES.SM,
  color: 'var(--text-primary)',
  bgcolor: 'var(--bg-primary)',
  border: '1px solid var(--border)',
  borderRadius: 1,
  px: 1,
  py: 0.25,
  height: 30,
} as const;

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
