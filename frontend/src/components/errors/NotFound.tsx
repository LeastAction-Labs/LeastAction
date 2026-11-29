/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useNavigate } from '@tanstack/react-router';

import { Button } from '@mui/material';

import NuggetPage from './NuggetPage';

/** The 404, the same in both themes. */
export default function NotFound() {
  const navigate = useNavigate();
  return (
    <NuggetPage
      glyph="404"
      title="Page not found"
      message="The link may be old, or the page was moved."
      science="Nothing at these coordinates. Gravity pulled it somewhere else."
      code="ERR_GRAVITY_404"
      actions={
        <>
          <Button variant="contained" onClick={() => void navigate({ to: '/', search: {} })}>
            Go home
          </Button>
          <Button variant="outlined" color="inherit" onClick={() => window.history.back()}>
            Go back
          </Button>
        </>
      }
    />
  );
}
