/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { Autocomplete, Chip, TextField } from '@mui/material';

import { tagStyle } from './scrollFeedShared';

interface Props {
  /** current tags */
  value: string[];
  onChange: (tags: string[]) => void;
  label?: string;
  helperText?: string;
  placeholder?: string;
}

const normalize = (raw: string[]) => {
  const out: string[] = [];
  for (const r of raw) {
    const t = r.trim().toLowerCase();
    if (t && !out.includes(t)) out.push(t);
  }
  return out;
};

/**
 * A tags editor rendered as a standard outlined form field (so it sits flush with the
 * other TextFields in the "add a document" surfaces). Type a tag and press Enter to add,
 * click the × to remove. Shared by upload + connect a tool so the user labels the
 * documents that flow in and they become browsable under Tags.
 */
export default function TagsInput({
  value,
  onChange,
  label = 'Tags',
  helperText,
  placeholder = 'Add a tag and press Enter…',
}: Props) {
  return (
    <Autocomplete
      multiple
      freeSolo
      size="small"
      options={[]}
      value={value}
      onChange={(_, v) => onChange(normalize(v as string[]))}
      renderTags={(vals, getTagProps) =>
        vals.map((option, index) => {
          const { key, ...chipProps } = getTagProps({ index });
          return (
            <Chip
              key={key}
              label={option}
              size="small"
              {...chipProps}
              sx={{
                height: 22,
                fontSize: '0.66rem',
                fontWeight: 700,
                bgcolor: tagStyle(option).bg,
                color: tagStyle(option).fg,
              }}
            />
          );
        })
      }
      renderInput={(params) => (
        <TextField
          {...params}
          label={label}
          placeholder={value.length ? '' : placeholder}
          helperText={helperText}
        />
      )}
    />
  );
}
