/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useState } from 'react';

import HomeIcon from '@mui/icons-material/Home';
import { Box, Chip, Typography } from '@mui/material';
import axios from 'axios';

import type { CatalogItem } from '@/components/browse/types';
import { AppBrand, HEADER_SX, HeaderActions } from '@/components/ui/AppHeader';
import { CORE_BACKEND_URL } from '@/config/urls';

interface ExplorerHeaderProps {
  folderPath: CatalogItem[];
  onNavigateTo: (item: CatalogItem | null, index: number) => void;
}

// Branding for the Explorer (config/system.yml explore_view): a custom logo
// replaces the LeastAction logo and wordmark; `name` is the view's label.
interface ExploreViewConfig {
  name?: string;
  logo_url?: string;
}

const formatName = (name: string) =>
  name.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());

export default function ExplorerHeader({ folderPath, onNavigateTo }: ExplorerHeaderProps) {
  const [branding, setBranding] = useState<ExploreViewConfig>({});

  useEffect(() => {
    axios
      .get<{ explore_view?: ExploreViewConfig }>(`${CORE_BACKEND_URL}/api/v1/system/info`, {
        withCredentials: true,
      })
      .then((res) => {
        if (res.data?.explore_view) setBranding(res.data.explore_view);
      })
      .catch(() => {});
  }, []);

  return (
    <Box sx={HEADER_SX}>
      <AppBrand
        view="business"
        label={branding.name || undefined}
        logoUrl={branding.logo_url || undefined}
        preview
      />

      {/* Breadcrumb */}
      <Box
        sx={{
          flex: 1,
          display: 'flex',
          alignItems: 'center',
          gap: 0.5,
          overflow: 'hidden',
        }}
      >
        <Chip
          icon={<HomeIcon sx={{ fontSize: '14px !important' }} />}
          label="Home"
          size="small"
          onClick={() => onNavigateTo(null, -1)}
          sx={{
            fontSize: '0.7rem',
            height: 22,
            cursor: 'pointer',
            bgcolor: folderPath.length === 0 ? 'var(--text-primary)' : 'var(--bg-primary)',
            color: folderPath.length === 0 ? 'var(--bg-secondary)' : 'var(--text-secondary)',
            border: '1px solid var(--border)',
            '&:hover': {
              bgcolor: folderPath.length === 0 ? 'var(--text-primary)' : 'var(--bg-tertiary)',
            },
          }}
        />
        {folderPath.map((folder, i) => (
          <Box key={folder.laui} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
            <Typography sx={{ fontSize: '0.65rem', color: 'var(--text-secondary)' }}>›</Typography>
            <Chip
              label={formatName(folder.name)}
              size="small"
              onClick={() => onNavigateTo(folder, i)}
              sx={{
                fontSize: '0.7rem',
                height: 22,
                cursor: 'pointer',
                bgcolor: i === folderPath.length - 1 ? 'var(--text-primary)' : 'var(--bg-primary)',
                color:
                  i === folderPath.length - 1 ? 'var(--bg-secondary)' : 'var(--text-secondary)',
                border: '1px solid var(--border)',
                '&:hover': {
                  bgcolor:
                    i === folderPath.length - 1 ? 'var(--text-primary)' : 'var(--bg-tertiary)',
                },
              }}
            />
          </Box>
        ))}
      </Box>

      <HeaderActions view="business" />
    </Box>
  );
}
