import type { Session } from '../types';

const KEY = 'reconciliation.session';

export const getSession = (): Session | null => JSON.parse(sessionStorage.getItem(KEY) ?? 'null');
export const setSession = (s: Session | null) =>
  s ? sessionStorage.setItem(KEY, JSON.stringify(s)) : sessionStorage.removeItem(KEY);
export const hasRole = (...roles: string[]) => !!getSession()?.roles.some((r) => roles.includes(r));

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const session = getSession();
  if (session) headers.set('Authorization', `Bearer ${session.token}`);
  // BASE_URL is the app's mount path (/advisory/), so requests go to /advisory/api/...
  const response = await fetch(`${import.meta.env.BASE_URL}api${path}`, { ...init, headers });
  if (response.status === 401 && session) {
    setSession(null);
    location.assign(import.meta.env.BASE_URL);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new Error(typeof detail === 'string' ? detail : detail ? 'The request was not valid.' : `Request failed (${response.status})`);
  }
  return response;
}

const json = (method: string, body: unknown): RequestInit => ({
  method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
});

export const api = {
  get: <T = any>(path: string) => send(path).then((r) => r.json() as Promise<T>),
  post: <T = any>(path: string, body: unknown = {}) => send(path, json('POST', body)).then((r) => r.json() as Promise<T>),
  put: <T = any>(path: string, body: unknown) => send(path, json('PUT', body)).then((r) => r.json() as Promise<T>),
  form: <T = any>(path: string, body: FormData) => send(path, { method: 'POST', body }).then((r) => r.json() as Promise<T>),
  download: async (path: string, name: string) => {
    const blob = await (await send(path)).blob();
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    URL.revokeObjectURL(link.href);
  },
};
