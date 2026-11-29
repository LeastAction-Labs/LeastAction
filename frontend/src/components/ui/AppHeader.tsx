/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useState } from 'react';

import { useNavigate } from '@tanstack/react-router';

import CheckIcon from '@mui/icons-material/Check';
import DarkModeOutlinedIcon from '@mui/icons-material/DarkModeOutlined';
import LightModeOutlinedIcon from '@mui/icons-material/LightModeOutlined';
import LogoutOutlinedIcon from '@mui/icons-material/LogoutOutlined';
import SettingsOutlinedIcon from '@mui/icons-material/SettingsOutlined';
import VpnKeyOutlinedIcon from '@mui/icons-material/VpnKeyOutlined';
import {
  Box,
  Chip,
  Divider,
  IconButton,
  ListItemIcon,
  ListSubheader,
  Menu,
  MenuItem,
  Tooltip,
  Typography,
} from '@mui/material';

import { FONT_FAMILIES } from '@/constants';
import { useAuth } from '@/contexts/AuthContext';
import { useTheme } from '@/contexts/ThemeContext';
import PhysicsAvatarIcon from '@/utils/physicsIcons';

import {
  MENU_SUBHEADER_SX,
  VIEWS,
  type ViewMode,
  changeViewMenuItems,
} from './changeViewMenuItems';

// One header frame, brand and set of controls for all three views (Developer,
// Explorer, Agents). Each view puts its own tools between the brand and the
// controls; everything else is the same everywhere.

/** The header bar itself: same height, surface and border in every view. */
export const HEADER_SX = {
  height: 52,
  px: 2,
  display: 'flex',
  alignItems: 'center',
  gap: 1.5,
  bgcolor: 'var(--bg-primary)',
  borderBottom: '1px solid var(--border)',
  flexShrink: 0,
} as const;

const ITEM_SX = { fontSize: '0.85rem' };

/**
 * Logo, wordmark and the view's name. A custom logo (the Explorer's branding
 * setting) replaces the logo and wordmark. Clicking goes to the view's home.
 */
export function AppBrand({
  view,
  label,
  logoUrl,
  preview = false,
}: {
  view: ViewMode;
  label?: string;
  logoUrl?: string;
  preview?: boolean;
}) {
  const { theme } = useTheme();
  const navigate = useNavigate();
  const home = VIEWS.find((v) => v.mode === view);
  return (
    <Box
      role="link"
      tabIndex={0}
      onClick={() => home && void navigate({ to: home.to, search: {} })}
      onKeyDown={(e) => e.key === 'Enter' && home && void navigate({ to: home.to, search: {} })}
      sx={{ display: 'flex', alignItems: 'center', gap: 1, cursor: 'pointer', flexShrink: 0 }}
    >
      {logoUrl ? (
        <Box
          component="img"
          src={logoUrl}
          alt=""
          sx={{ height: 26, maxWidth: 140, objectFit: 'contain' }}
        />
      ) : (
        <>
          <Box
            component="img"
            src="/Logo_square.svg"
            alt=""
            sx={{
              height: 24,
              width: 24,
              display: 'block',
              filter: theme === 'black' ? 'invert(1)' : 'none',
            }}
          />
          <Typography
            sx={{
              fontFamily: FONT_FAMILIES.BRAND,
              fontWeight: 700,
              fontSize: '1.05rem',
              letterSpacing: '-0.02em',
              color: 'var(--text-primary)',
            }}
          >
            LeastAction
          </Typography>
        </>
      )}
      <Typography sx={{ fontSize: '0.8rem', fontWeight: 500, color: 'var(--text-secondary)' }}>
        {label ?? home?.short}
      </Typography>
      {preview && (
        <Chip
          label="Preview"
          size="small"
          variant="outlined"
          sx={{
            height: 18,
            fontSize: '0.6rem',
            fontWeight: 600,
            letterSpacing: '0.03em',
            color: 'var(--accent)',
            borderColor: 'var(--accent-line)',
          }}
        />
      )}
    </Box>
  );
}

/**
 * The right-hand controls, identical in every view: the settings gear (Change
 * view, Theme, Claude Code + MCP, Log out) and the physics avatar (hover for
 * its concept, click to pick another).
 */
export function HeaderActions({ view }: { view: ViewMode }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const { theme, setTheme } = useTheme();
  const { logout } = useAuth();
  const close = () => setAnchor(null);

  const logOut = async () => {
    close();
    await logout();
    window.location.replace('/public/login');
  };

  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexShrink: 0 }}>
      <Tooltip title="Settings">
        <IconButton
          size="small"
          aria-label="Settings"
          onClick={(e) => setAnchor(e.currentTarget)}
          sx={{ color: 'var(--text-secondary)', '&:hover': { color: 'var(--text-primary)' } }}
        >
          <SettingsOutlinedIcon sx={{ fontSize: 20 }} />
        </IconButton>
      </Tooltip>
      <IconButton
        size="small"
        aria-label="Physics avatar"
        sx={{
          p: 0.5,
          color: 'var(--text-primary)',
          bgcolor: 'var(--bg-secondary)',
          border: '1px solid var(--border)',
          '&:hover': { bgcolor: 'var(--bg-tertiary)' },
        }}
      >
        <PhysicsAvatarIcon size={24} />
      </IconButton>

      <Menu
        anchorEl={anchor}
        open={Boolean(anchor)}
        onClose={close}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: { minWidth: 220 } } }}
      >
        {changeViewMenuItems(view, close, ITEM_SX)}
        <Divider />
        <ListSubheader sx={MENU_SUBHEADER_SX}>Theme</ListSubheader>
        {(['black', 'white'] as const).map((t) => (
          <MenuItem
            key={t}
            selected={theme === t}
            onClick={() => {
              setTheme(t);
              close();
            }}
            sx={ITEM_SX}
          >
            <ListItemIcon sx={{ color: 'inherit' }}>
              {t === 'black' ? (
                <DarkModeOutlinedIcon sx={{ fontSize: 18 }} />
              ) : (
                <LightModeOutlinedIcon sx={{ fontSize: 18 }} />
              )}
            </ListItemIcon>
            {t === 'black' ? 'Dark' : 'Light'}
            {theme === t && <CheckIcon sx={{ ml: 'auto', pl: 1, fontSize: 18 }} />}
          </MenuItem>
        ))}
        <Divider />
        <MenuItem
          onClick={() => {
            close();
            window.open('/mcp-token', '_blank', 'noopener');
          }}
          sx={ITEM_SX}
        >
          <ListItemIcon sx={{ color: 'inherit' }}>
            <VpnKeyOutlinedIcon sx={{ fontSize: 18 }} />
          </ListItemIcon>
          Claude Code + MCP
        </MenuItem>
        <MenuItem onClick={() => void logOut()} sx={ITEM_SX}>
          <ListItemIcon sx={{ color: 'inherit' }}>
            <LogoutOutlinedIcon sx={{ fontSize: 18 }} />
          </ListItemIcon>
          Log out
        </MenuItem>
      </Menu>
    </Box>
  );
}
