/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// Pure helper functions for JSON field type detection.
// Used by both FancyJsonEditor and ModalForm.

export type DataType = 'string' | 'number' | 'boolean' | 'array' | 'object' | 'null';

export const getDataType = (value: any): DataType => {
  if (value === null) return 'null';
  if (Array.isArray(value)) return 'array';
  if (typeof value === 'object') return 'object';
  if (typeof value === 'boolean') return 'boolean';
  if (typeof value === 'number') return 'number';
  return 'string';
};

export const isLockedValue = (value: any): boolean => {
  if (typeof value !== 'string') return false;
  return /^\{\{.+\}\}$/.test(value);
};

// Matches "_laui", "laui", "_lauis", "lauis" at end, or key === 'action'.
// Returns false if value is locked.
export const isLauiKey = (key: string, value?: any): boolean => {
  if (value !== undefined && isLockedValue(value)) return false;
  if (key === 'action') return true;
  return key !== 'parent_laui' && /_?lauis?$/i.test(key);
};

export const getItemTypeFromKey = (key: string): string => {
  if (key === 'action') return 'action';
  const normalizedKey = key.toLowerCase().replace(/[_\s]/g, '');

  if (normalizedKey === 'accountlaui') return 'folder.account';
  if (normalizedKey === 'projectlaui') return 'folder.project';
  if (normalizedKey === 'workflowfolderlaui' || normalizedKey === 'workflowlaui')
    return 'folder.workflow';

  const match = key.match(/^(.+?)(_?lauis?)$/i);
  if (match) return match[1].toLowerCase();

  return key.replace(/_?lauis?$/i, '').toLowerCase();
};

export const createArrayTemplate = (item: any): any => {
  if (item === null || item === undefined) return '';

  const itemType = getDataType(item);

  if (itemType === 'object') {
    const template: Record<string, any> = {};
    Object.keys(item).forEach((k) => {
      const v = item[k];
      if (isLockedValue(v)) {
        template[k] = v;
      } else {
        const vType = getDataType(v);
        if (vType === 'string') template[k] = '';
        else if (vType === 'number') template[k] = 0;
        else if (vType === 'boolean') template[k] = false;
        else if (vType === 'object') template[k] = createArrayTemplate(v);
        else if (vType === 'array') template[k] = [];
        else template[k] = '';
      }
    });
    return template;
  } else if (itemType === 'string') {
    return isLockedValue(item) ? item : '';
  } else if (itemType === 'number') {
    return 0;
  } else if (itemType === 'boolean') {
    return false;
  } else if (itemType === 'array') {
    return [];
  }

  return '';
};

// ── Secrets ─────────────────────────────────────────────────────────────
// Connection content (and any JSON field) can hold credentials. They are
// shown as SECRET_MASK until the user clicks the eye. Only values that look
// like credentials are hidden: by key name, or a URL with a password in it.

export const SECRET_MASK = '********';

// Whole normalised keys (lowercase, letters and digits only).
const SECRET_KEYS = new Set([
  'pwd',
  'pass',
  'token',
  'key',
  'secret',
  'auth',
  'authorization',
  'cookie',
  'dsn',
]);
// Parts of a normalised key.
const SECRET_KEY_PARTS = [
  'password',
  'passwd',
  'passphrase',
  'secret',
  'apikey',
  'apitoken',
  'accesskey',
  'privatekey',
  'clientsecret',
  'credential',
  'signingkey',
  'encryptionkey',
  'masterkey',
  'accountkey',
  'sharedkey',
  'sastoken',
  'connectionstring',
  'webhookurl',
];
// scheme://user:password@host
const CREDENTIAL_URL = /^[a-z][a-z0-9+.-]*:\/\/[^\s/:@]+:[^\s/@]+@/i;

/** True when a key names a credential (password, api_key, github_token, ...). */
export const isSensitiveKey = (key: string): boolean => {
  const k = key.toLowerCase().replace(/[^a-z0-9]/g, '');
  if (!k) return false;
  if (SECRET_KEYS.has(k)) return true;
  if (SECRET_KEY_PARTS.some((part) => k.includes(part))) return true;
  return k.endsWith('token'); // github_token, bot_token; not max_tokens or token_url
};

/** True when a string value is itself a credential, whatever its key. */
export const isCredentialUrl = (value: unknown): boolean =>
  typeof value === 'string' && CREDENTIAL_URL.test(value);

const maskable = (value: string): boolean => value !== '' && !isLockedValue(value);

/**
 * A copy with every secret string replaced by SECRET_MASK: values under a
 * sensitive key (all strings below it, for an object or array), and URLs that
 * carry a password. Placeholders ({{...}}) and empty values are left alone.
 */
export const maskSecrets = (node: unknown, inSecret = false): unknown => {
  if (typeof node === 'string') {
    return (inSecret || isCredentialUrl(node)) && maskable(node) ? SECRET_MASK : node;
  }
  if (Array.isArray(node)) return node.map((v) => maskSecrets(v, inSecret));
  if (node && typeof node === 'object') {
    return Object.fromEntries(
      Object.entries(node as Record<string, unknown>).map(([k, v]) => [
        k,
        maskSecrets(v, inSecret || isSensitiveKey(k)),
      ]),
    );
  }
  return node;
};

/** True when maskSecrets would hide anything. */
export const hasSecrets = (node: unknown): boolean =>
  JSON.stringify(maskSecrets(node)) !== JSON.stringify(node);

/**
 * Puts the real values back wherever an edited copy still holds SECRET_MASK,
 * taking them from the same path in `original`. A secret the user replaced
 * keeps its new value; one left masked is never saved as the mask.
 */
export const unmaskSecrets = (edited: unknown, original: unknown): unknown => {
  if (edited === SECRET_MASK) return typeof original === 'string' ? original : edited;
  if (Array.isArray(edited)) {
    return edited.map((v, i) =>
      unmaskSecrets(v, Array.isArray(original) ? original[i] : undefined),
    );
  }
  if (edited && typeof edited === 'object') {
    const orig =
      original && typeof original === 'object' && !Array.isArray(original)
        ? (original as Record<string, unknown>)
        : {};
    return Object.fromEntries(
      Object.entries(edited as Record<string, unknown>).map(([k, v]) => [
        k,
        unmaskSecrets(v, orig[k]),
      ]),
    );
  }
  return edited;
};
