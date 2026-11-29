/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { type Theme, alpha, createTheme } from '@mui/material/styles';

import { FONT_FAMILIES } from '@/constants';

export type AppTheme = 'black' | 'white';

// The same values as the CSS tokens in src/theme.scss; change both together.
// Every MUI component that is not styled by hand (menus, dialogs, tooltips,
// pickers, the data grid, chart axes and tooltips) takes its colors from here,
// so it follows the app theme instead of staying light.
const TOKENS = {
  black: {
    page: '#000000',
    card: '#141414',
    raised: '#1e1e1e',
    text: '#ffffff',
    textSecondary: '#c8c8c8',
    textDisabled: '#646464',
    border: '#3c3c3f',
    selected: '#615c5c',
    accent: '#ff5256', // the hint of red
    error: '#ef5350',
  },
  white: {
    page: '#fafafa',
    card: '#ffffff',
    raised: '#f2f2f4',
    text: '#1d1d1f',
    textSecondary: '#6e6e73',
    textDisabled: '#a0a0a0',
    border: '#e3e3e6',
    selected: '#ecedf4',
    accent: '#5d68b0', // brand indigo, used sparingly
    error: '#d32f2f',
  },
} as const;

export function buildMuiTheme(theme: AppTheme): Theme {
  const t = TOKENS[theme];
  const dark = theme === 'black';
  return createTheme({
    // Central corner-radius lever: sx `borderRadius: 1` -> 6px, `2` -> 12px.
    shape: { borderRadius: 6 },
    palette: {
      mode: dark ? 'dark' : 'light',
      primary: { main: t.accent, contrastText: '#ffffff' },
      error: { main: t.error },
      background: { default: t.page, paper: t.card },
      text: { primary: t.text, secondary: t.textSecondary, disabled: t.textDisabled },
      divider: t.border,
      action: {
        hover: alpha(t.text, dark ? 0.06 : 0.04),
        selected: alpha(t.accent, dark ? 0.14 : 0.08),
      },
    },
    typography: {
      fontFamily: FONT_FAMILIES.PRIMARY,
      fontSize: 13,
    },
    components: {
      // Sentence case everywhere: buttons and tabs read like the rest of the UI.
      MuiTab: {
        styleOverrides: {
          root: { fontFamily: FONT_FAMILIES.PRIMARY, textTransform: 'none' },
        },
      },
      // Dark mode paints an elevation gradient on Paper; keep surfaces flat.
      MuiPaper: {
        styleOverrides: { root: { backgroundImage: 'none' } },
      },
      MuiPopover: {
        styleOverrides: { paper: { border: `1px solid ${t.border}` } },
      },
      MuiMenu: {
        styleOverrides: { paper: { border: `1px solid ${t.border}` } },
      },
      MuiDialog: {
        styleOverrides: { paper: { border: dark ? `1px solid ${t.border}` : undefined } },
      },
      // Primary buttons are ink, not accent: the page stays mostly white or
      // mostly black, and the accent stays a hint.
      MuiButton: {
        styleOverrides: { root: { textTransform: 'none' } },
        variants: [
          {
            props: { variant: 'contained', color: 'primary' },
            style: {
              backgroundColor: t.text,
              color: t.card,
              '&:hover': { backgroundColor: alpha(t.text, 0.85) },
            },
          },
        ],
      },
      // A focused field gets an ink outline, so a red focus ring in the dark
      // theme is never mistaken for an error.
      MuiOutlinedInput: {
        styleOverrides: {
          root: {
            '&.Mui-focused:not(.Mui-error) .MuiOutlinedInput-notchedOutline': {
              borderColor: t.textSecondary,
            },
          },
        },
      },
      MuiInputLabel: {
        styleOverrides: {
          root: { '&.Mui-focused:not(.Mui-error)': { color: t.textSecondary } },
        },
      },
      MuiTooltip: {
        styleOverrides: {
          tooltip: {
            backgroundColor: dark ? t.raised : t.text,
            color: dark ? t.text : t.card,
            border: dark ? `1px solid ${t.border}` : undefined,
          },
          arrow: { color: dark ? t.raised : t.text },
        },
      },
    },
  });
}
