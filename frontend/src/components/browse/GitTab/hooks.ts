/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useState } from 'react';

interface Loaded<T> {
  key: string;
  data: T | null;
  error: string | null;
}

/**
 * Loads data again when `key` or `version` changes. A refresh keeps the last data on screen; a
 * new key (another run, filter or page) does too until the answer is there, marked as `stale`.
 */
export function useLoaded<T>(key: string, version: number, load: () => Promise<T>) {
  const [loaded, setLoaded] = useState<Loaded<T> | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!key) {
      setLoaded(null);
      return undefined;
    }
    let current = true;
    setLoading(true);
    load()
      .then((data) => {
        if (current) setLoaded({ key, data, error: null });
      })
      .catch((e: unknown) => {
        const error = e instanceof Error ? e.message : 'The request failed';
        if (current) {
          setLoaded((before) => ({ key, data: before?.key === key ? before.data : null, error }));
        }
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
    // `load` is described completely by `key`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, version]);

  return {
    data: loaded?.data ?? null,
    error: loaded?.key === key ? loaded.error : null,
    stale: loaded?.key !== key,
    loading,
  };
}

/** A text that follows the input after a short pause, so typing does not send a request per key. */
export function useDebounced(value: string, ms = 300): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}
