/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { createFileRoute } from '@tanstack/react-router';

import { Box, Button, Typography } from '@mui/material';

import { LeftSidebar, TopHeader } from '@/components/browse';
import OrbitMark from '@/components/ui/OrbitMark';
import { CONTACT_URL } from '@/config/urls';
import { CatalogProvider } from '@/contexts/CatalogContext';

// The marketplace backend is shut down, so this screen shows "coming soon"
// instead of MarketplaceLayout (kept in components/marketplace for its return).

interface MarketplaceSearchParams {
  q?: string;
  laui?: string;
}

export const Route = createFileRoute('/marketplace')({
  component: RouteComponent,
  validateSearch: (search: Record<string, unknown>): MarketplaceSearchParams => {
    return {
      q: typeof search.q === 'string' ? search.q : undefined,
      laui: typeof search.laui === 'string' ? search.laui : undefined,
    };
  },
});

function RouteComponent() {
  return (
    <CatalogProvider>
      <Box
        sx={{
          bgcolor: 'var(--bg-primary)',
          color: 'var(--text-primary)',
          height: '100vh',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        <TopHeader />
        <Box sx={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
          <LeftSidebar />
          <Box
            sx={{
              flex: 1,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              px: 2,
            }}
          >
            <Box sx={{ maxWidth: 440, textAlign: 'center' }}>
              <Box
                sx={{
                  display: 'flex',
                  justifyContent: 'center',
                  color: 'var(--text-secondary)',
                  mb: 2,
                }}
              >
                <OrbitMark size={72} animate />
              </Box>
              <Typography sx={{ fontSize: '1.15rem', fontWeight: 600, mb: 0.75 }}>
                The Marketplace is coming soon
              </Typography>
              <Typography sx={{ fontSize: '0.9rem', color: 'var(--text-secondary)', mb: 3 }}>
                Need it sooner, or want a private marketplace for your team? Get in touch.
              </Typography>
              <Button
                variant="contained"
                href={CONTACT_URL}
                target="_blank"
                rel="noopener noreferrer"
              >
                Contact us
              </Button>
            </Box>
          </Box>
        </Box>
      </Box>
    </CatalogProvider>
  );
}
