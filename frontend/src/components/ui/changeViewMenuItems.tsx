/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import type { ReactElement } from 'react';

import ExploreOutlinedIcon from '@mui/icons-material/ExploreOutlined';
import SmartToyOutlinedIcon from '@mui/icons-material/SmartToyOutlined';
import TerminalOutlinedIcon from '@mui/icons-material/TerminalOutlined';
import { ListItemIcon, ListSubheader, MenuItem, type SxProps, type Theme } from '@mui/material';

// The three surfaces. `mode` is what the sign-in page stores in la_view_mode,
// which the bare "/" route reads to pick where to land.
export type ViewMode = 'developer' | 'business' | 'agent';

export const VIEWS: {
  mode: ViewMode;
  to: '/path' | '/explore' | '/agents';
  label: string;
  short: string;
  Icon: typeof ExploreOutlinedIcon;
}[] = [
  {
    mode: 'agent',
    to: '/agents',
    label: 'Agent view',
    short: 'Agents',
    Icon: SmartToyOutlinedIcon,
  },
  {
    mode: 'business',
    to: '/explore',
    label: 'Explorer view',
    short: 'Explorer',
    Icon: ExploreOutlinedIcon,
  },
  {
    mode: 'developer',
    to: '/path',
    label: 'Developer view',
    short: 'Developer',
    Icon: TerminalOutlinedIcon,
  },
];

/** Section heading inside a header menu ("Change view", "Theme"). */
export const MENU_SUBHEADER_SX = {
  fontSize: '0.68rem',
  fontWeight: 700,
  textTransform: 'uppercase',
  letterSpacing: '0.06em',
  lineHeight: 2.4,
  bgcolor: 'transparent',
  color: 'text.secondary',
} as const;

/**
 * The "Change view" section of the settings menu: a subheader and one item per
 * other view. Returned as an array (not a Fragment) so it can sit directly
 * inside an MUI <Menu>. A view opens in a new tab, so whatever is running in
 * this one (a chat, a task run) is not lost; the choice is still remembered
 * for the next bare "/".
 */
export function changeViewMenuItems(
  current: ViewMode,
  onPicked: () => void,
  itemSx?: SxProps<Theme>,
): ReactElement[] {
  const pick = (mode: ViewMode, to: string) => {
    localStorage.setItem('la_view_mode', mode);
    onPicked();
    window.open(to, '_blank', 'noopener');
  };
  return [
    <ListSubheader key="change-view" sx={MENU_SUBHEADER_SX}>
      Change view
    </ListSubheader>,
    ...VIEWS.filter((v) => v.mode !== current).map(({ mode, to, label, Icon }) => (
      <MenuItem key={mode} onClick={() => pick(mode, to)} sx={itemSx}>
        <ListItemIcon sx={{ color: 'inherit' }}>
          <Icon sx={{ fontSize: 18 }} />
        </ListItemIcon>
        {label}
      </MenuItem>
    )),
  ];
}
