import { useCallback, useEffect, useState } from 'react';
import { api } from '../services/api';

/** Load a GET endpoint; pass null to skip. */
export function useApi<T = any>(path: string | null) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);
  useEffect(() => {
    if (!path) return;
    let live = true;
    setError('');
    api.get<T>(path).then((d) => live && setData(d)).catch((e: Error) => live && setError(e.message));
    return () => { live = false; };
  }, [path, version]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, error, reload };
}

/** Run a mutation and surface its outcome. */
export function useAction(after?: () => void) {
  const [message, setMessage] = useState<{ kind: 'success' | 'error'; text: string }>();
  const run = useCallback(async (work: () => Promise<unknown>, success = 'Saved') => {
    try {
      await work();
      setMessage({ kind: 'success', text: success });
      after?.();
      return true;
    } catch (e) {
      setMessage({ kind: 'error', text: (e as Error).message });
      return false;
    }
  }, [after]);
  return { run, message, clear: () => setMessage(undefined) };
}
