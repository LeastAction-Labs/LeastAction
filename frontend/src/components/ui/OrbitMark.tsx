/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useId } from 'react';

import { Box } from '@mui/material';

const REDUCED_MOTION =
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/**
 * The one science mark used across the app's quiet moments (404, errors,
 * empty panels, loading): a mass, a tilted orbit, and a body on it in the
 * accent color. Drawn in `currentColor`, so it follows the surrounding text.
 * `animate` sends the body round its orbit (skipped for reduced motion).
 */
export default function OrbitMark({
  size = 32,
  animate = false,
}: {
  size?: number;
  animate?: boolean;
}) {
  const id = useId().replace(/:/g, '');
  const orbit = 'M6,32 a26,11 0 1,0 52,0 a26,11 0 1,0 -52,0';
  return (
    <Box
      component="svg"
      viewBox="0 0 64 64"
      width={size}
      height={size}
      aria-hidden
      sx={{ display: 'block', flexShrink: 0, overflow: 'visible' }}
    >
      <g transform="rotate(-24 32 32)">
        <path
          id={`orbit-${id}`}
          d={orbit}
          fill="none"
          stroke="currentColor"
          strokeOpacity="0.35"
          strokeWidth="1.5"
          strokeDasharray="2.5 3.5"
        />
        <circle cx="32" cy="32" r="5" fill="currentColor" />
        {animate && !REDUCED_MOTION ? (
          <circle r="3.2" fill="var(--accent)">
            <animateMotion dur="5s" repeatCount="indefinite">
              <mpath href={`#orbit-${id}`} />
            </animateMotion>
          </circle>
        ) : (
          <circle cx="58" cy="32" r="3.2" fill="var(--accent)" />
        )}
      </g>
    </Box>
  );
}
