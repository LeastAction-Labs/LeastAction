/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */

// Colored chips that work in both themes. --tint-mix and --ink-mix are 0% in the
// light theme (the colors as designed) and pull toward the dark surfaces / light
// text in the dark theme (src/theme.scss).

/** A chip background: `pastel` in the light theme, a dark tint of `fg` in the dark one. */
export const tint = (pastel: string, fg: string): string =>
  `color-mix(in srgb, ${pastel}, color-mix(in srgb, ${fg} 22%, var(--bg-secondary)) var(--tint-mix))`;

/** Chip or status text in `fg`, lifted toward the text color in the dark theme. */
export const ink = (fg: string): string =>
  `color-mix(in srgb, ${fg}, var(--text-primary) var(--ink-mix))`;
