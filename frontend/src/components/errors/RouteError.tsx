/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { type ErrorComponentProps, useRouter } from '@tanstack/react-router';

import { Button } from '@mui/material';

import NuggetPage from './NuggetPage';

/** Shown when a page crashes while rendering or loading, instead of plain red text. */
export default function RouteError({ error, reset }: ErrorComponentProps) {
  const router = useRouter();
  const err = error instanceof Error ? error : new Error(String(error));
  return (
    <NuggetPage
      glyph="ΔS > 0"
      title="Something went wrong"
      message={err.message || 'This page stopped unexpectedly.'}
      science="Entropy went up. A retry usually brings it back down."
      code="ERR_ENTROPY"
      details={err.stack}
      actions={
        <>
          <Button
            variant="contained"
            onClick={() => {
              reset();
              void router.invalidate();
            }}
          >
            Retry
          </Button>
          <Button variant="outlined" color="inherit" onClick={() => window.location.assign('/')}>
            Go home
          </Button>
        </>
      }
    />
  );
}
