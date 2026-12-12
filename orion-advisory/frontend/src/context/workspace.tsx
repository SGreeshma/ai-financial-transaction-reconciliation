import { createContext, ReactNode, useContext, useMemo, useState } from 'react';
import { useApi } from '../hooks/useApi';
import type { Row } from '../types';

const KEY = 'reconciliation.client';
interface Selection { clientId: number; personId: number | ''; accountId: number | '' }

export interface Workspace {
  client?: Row;
  personId: number | '';
  accountId: number | '';
  persons: Row[];
  accounts: Row[];
  master?: Row;
  /** Account numbers in the current client / person / account context. */
  accountNumbers: Set<string>;
  /** Query string for endpoints that take a scope. */
  query: string;
  select: (clientId: number) => void;
  setPerson: (id: number | '') => void;
  setAccount: (id: number | '') => void;
  clear: () => void;
}

const Context = createContext<Workspace>(null!);
export const useWorkspace = () => useContext(Context);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const master = useApi<Row>('/master');
  const [selection, setSelection] = useState<Selection | null>(() => JSON.parse(sessionStorage.getItem(KEY) ?? 'null'));
  const update = (next: Selection | null) => {
    if (next) sessionStorage.setItem(KEY, JSON.stringify(next));
    else sessionStorage.removeItem(KEY);
    setSelection(next);
  };

  const value = useMemo<Workspace>(() => {
    const { clientId = 0, personId = '', accountId = '' } = selection ?? {};
    const data = master.data;
    const client = data?.households.find((h: Row) => h.id === clientId);
    const persons: Row[] = data?.persons.filter((p: Row) => p.household_id === clientId) ?? [];
    const accounts: Row[] = data?.accounts.filter((a: Row) => a.household_id === clientId && (!personId || a.person_id === personId)) ?? [];
    const inScope = accounts.filter((a) => !accountId || a.id === accountId);
    const query = `household_id=${clientId}${personId ? `&person_id=${personId}` : ''}${accountId ? `&account_id=${accountId}` : ''}`;
    return {
      client, personId, accountId, persons, accounts, master: data, query,
      accountNumbers: new Set(inScope.map((a) => a.account_number)),
      select: (id) => update({ clientId: id, personId: '', accountId: '' }),
      setPerson: (id) => update({ clientId, personId: id, accountId: '' }),
      setAccount: (id) => update({ clientId, personId, accountId: id }),
      clear: () => update(null),
    };
  }, [selection, master.data]);

  return <Context.Provider value={value}>{children}</Context.Provider>;
}
