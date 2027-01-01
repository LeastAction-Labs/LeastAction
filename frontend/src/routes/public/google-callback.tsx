/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { createFileRoute } from '@tanstack/react-router';
import { useEffect, useState } from 'react';

import { Box, CircularProgress, Container, Paper, Typography } from '@mui/material';

import { exchangeGoogleCode } from '@/services/am.service';

export const Route = createFileRoute('/public/google-callback')({
  component: RouteComponent,
});

/**
 * Google OAuth popup landing page. Google redirects here with `?code&state`; we exchange
 * the code for tokens (the backend adds the client secret), postMessage them back to the
 * opener (the Connect-a-tool dialog), and close. The opener validates `state` and stores
 * the tokens under its OAuth field.
 */
function RouteComponent() {
  const [error, setError] = useState('');

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const code = params.get('code');
    const state = params.get('state') || '';
    const oauthError = params.get('error');

    const post = (payload: Record<string, unknown>) => {
      if (window.opener) {
        window.opener.postMessage({ source: 'google-oauth', ...payload }, window.location.origin);
        window.close();
      }
    };

    if (oauthError) {
      setError(oauthError);
      post({ ok: false, error: oauthError, state });
      return;
    }
    if (!code) {
      setError('No authorization code returned.');
      return;
    }

    void (async () => {
      try {
        const tokens = await exchangeGoogleCode(code, `${window.location.origin}/public/google-callback`);
        post({ ok: true, tokens, state });
      } catch (e) {
        const msg = e instanceof Error ? e.message : 'Token exchange failed';
        setError(msg);
        post({ ok: false, error: msg, state });
      }
    })();
  }, []);

  return (
    <Container component="main" maxWidth="sm">
      <Box sx={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Paper elevation={3} sx={{ p: 4, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
          {error ? (
            <Typography sx={{ color: '#dc2626' }}>Could not connect Google: {error}</Typography>
          ) : (
            <>
              <CircularProgress />
              <Typography>Connecting your Google account…</Typography>
            </>
          )}
        </Paper>
      </Box>
    </Container>
  );
}
