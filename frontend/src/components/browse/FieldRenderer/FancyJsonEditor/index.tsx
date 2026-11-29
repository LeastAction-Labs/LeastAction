/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useMemo, useRef, useState } from 'react';

import {
  Code as CodeIcon,
  VisibilityOffOutlined as HiddenIcon,
  VisibilityOutlined as ShownIcon,
  TuneOutlined as TuneIcon,
} from '@mui/icons-material';
import { Alert, Box, IconButton, ToggleButton, ToggleButtonGroup, Tooltip } from '@mui/material';

import { MonacoField } from '@/components/ui';

import type { FieldRendererProps } from '../types';
import { JsonFormRenderer } from './JsonFormRenderer';
import { hasSecrets, maskSecrets, unmaskSecrets } from './fieldDetection';
import { useJsonState } from './useJsonState';

/** The JSON text with secrets masked; unparseable text is returned as is. */
const maskJsonText = (text: string): string => {
  try {
    return JSON.stringify(maskSecrets(JSON.parse(text)), null, 2);
  } catch {
    return text;
  }
};

type EditorMode = 'json' | 'ui';

interface FancyJsonEditorProps extends Pick<FieldRendererProps, 'field' | 'value' | 'onChange'> {
  isReadOnly?: boolean;
  mode?: string;
}

export function FancyJsonEditor({
  field,
  value,
  onChange,
  isReadOnly = false,
  mode,
}: FancyJsonEditorProps) {
  const [editorMode, setEditorMode] = useState<EditorMode>('ui');

  const isEmpty = value == null || value === '' || value === '{}' || value === 'null';
  const defaultValue =
    isEmpty && (mode === 'edit' || mode === 'create')
      ? (field.default ?? field.sample_placeholder ?? null)
      : null;

  const state = useJsonState({
    initialValue: defaultValue ?? value,
    fieldName: field.name,
    onChange,
  });

  const readOnly = isReadOnly || mode === 'view';

  // Secrets in the raw JSON view: masked until the eye is clicked. While
  // editing masked text, the real values are taken from a snapshot and put
  // back on every change, so a value left as the mask is never saved.
  // In view mode the text is masked whenever it holds secrets. In edit mode
  // masking starts only when the JSON view opens or "Hide" is clicked, so a
  // secret typed in the middle of editing does not swap the text under you.
  const [secretsShown, setSecretsShown] = useState(false);
  const [editMasked, setEditMasked] = useState(false);
  const containsSecrets = useMemo(() => hasSecrets(state.parsedValue), [state.parsedValue]);
  const masking = readOnly ? containsSecrets && !secretsShown : editMasked;
  const [maskedText, setMaskedText] = useState('');
  const originalRef = useRef<unknown>(null);
  const startMasking = () => {
    originalRef.current = state.parsedValue;
    setMaskedText(maskJsonText(state.jsonText));
    setEditMasked(true);
  };

  const handleModeChange = (_: React.MouseEvent<HTMLElement>, newMode: EditorMode | null) => {
    if (!newMode) return;
    if (newMode === 'ui' && state.parseError) return; // block switch on bad JSON
    if (newMode === 'json' && !readOnly && containsSecrets && !secretsShown) startMasking();
    else setEditMasked(false);
    setEditorMode(newMode);
  };

  const toggleSecrets = () => {
    if (masking) {
      setSecretsShown(true);
      setEditMasked(false);
    } else {
      setSecretsShown(false);
      if (!readOnly) startMasking();
    }
  };

  const handleMaskedChange = (text: string) => {
    setMaskedText(text);
    try {
      const restored = unmaskSecrets(JSON.parse(text), originalRef.current);
      state.handleMonacoChange(JSON.stringify(restored, null, 2));
    } catch {
      state.handleMonacoChange(text); // invalid JSON: shows the error, saves nothing
    }
  };

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
      {/* Header row: show secrets (raw JSON only) + toggle */}
      <Box sx={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: 0.5 }}>
        {editorMode === 'json' && containsSecrets && (
          <Tooltip
            title={
              state.parseError ? 'Fix JSON errors first' : masking ? 'Show secrets' : 'Hide secrets'
            }
          >
            <span>
              <IconButton
                size="small"
                aria-label={masking ? 'Show secrets' : 'Hide secrets'}
                onClick={toggleSecrets}
                disabled={!!state.parseError}
                sx={{ color: 'var(--text-secondary)' }}
              >
                {masking ? (
                  <ShownIcon sx={{ fontSize: 18 }} />
                ) : (
                  <HiddenIcon sx={{ fontSize: 18 }} />
                )}
              </IconButton>
            </span>
          </Tooltip>
        )}
        <ToggleButtonGroup
          size="small"
          exclusive
          value={editorMode}
          onChange={handleModeChange}
          sx={{
            '& .MuiToggleButton-root': {
              color: 'var(--text-secondary)',
              borderColor: 'var(--border)',
              fontSize: '11px',
              gap: 0.5,
              px: 1.5,
              py: 0.5,
              textTransform: 'none',
              '&.Mui-selected': {
                bgcolor: 'var(--bg-tertiary)',
                color: 'var(--text-primary)',
              },
            },
          }}
        >
          <Tooltip title={state.parseError ? 'Fix JSON errors before switching' : 'Form editor'}>
            {/* span needed so Tooltip works on disabled button */}
            <span>
              <ToggleButton
                value="ui"
                aria-label="UI editor"
                disabled={!!state.parseError}
                sx={{ pointerEvents: state.parseError ? 'none' : undefined }}
              >
                <TuneIcon sx={{ fontSize: 14 }} />
                UI
              </ToggleButton>
            </span>
          </Tooltip>
          <Tooltip title="Raw JSON editor">
            <ToggleButton value="json" aria-label="JSON editor">
              <CodeIcon sx={{ fontSize: 14 }} />
              JSON
            </ToggleButton>
          </Tooltip>
        </ToggleButtonGroup>
      </Box>

      {/* Parse error banner (JSON mode only) */}
      {editorMode === 'json' && state.parseError && (
        <Alert
          severity="warning"
          sx={{
            py: 0.25,
            fontSize: '12px',
            bgcolor: 'var(--bg-tertiary)',
            color: 'var(--warning, #f59e0b)',
            '& .MuiAlert-icon': { color: 'var(--warning, #f59e0b)' },
          }}
        >
          {state.parseError}
        </Alert>
      )}

      {/* Editor area */}
      {editorMode === 'json' ? (
        <MonacoField
          field={field}
          value={!masking ? state.jsonText : readOnly ? maskJsonText(state.jsonText) : maskedText}
          onChange={(_name, text) =>
            masking ? handleMaskedChange(text as string) : state.handleMonacoChange(text as string)
          }
          isReadOnly={readOnly}
          mode={mode}
        />
      ) : (
        <Box
          sx={{
            border: '1px solid var(--border)',
            borderRadius: 1,
            bgcolor: 'var(--bg-primary)',
            p: 2,
            overflowY: 'auto',
            maxHeight: 'calc(100vh - 310px)',
          }}
        >
          <JsonFormRenderer
            parsedValue={state.parsedValue}
            readOnly={readOnly}
            onUiChange={state.handleUiChange}
            onAddKey={state.handleAddKey}
            onRemoveKey={state.handleRemoveKey}
            fieldSchema={field.properties}
          />
        </Box>
      )}
    </Box>
  );
}
