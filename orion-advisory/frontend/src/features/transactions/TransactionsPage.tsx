import { DataTable } from '../../components/DataTable';
import { Page } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useApi } from '../../hooks/useApi';
import type { Row } from '../../types';
import { RecordDrawer } from './RecordDrawer';
import { useState } from 'react';

export default function TransactionsPage() {
  const ws = useWorkspace();
  const { data, error } = useApi<Row[]>(`/records?household_id=${ws.client!.id}`);
  const [open, setOpen] = useState<string | null>(null);
  const rows = data?.filter((r) => (!ws.personId || r.person_id === ws.personId)
    && (!ws.accountId || r.account_id === ws.accountId));

  return (
    <Page title="Transactions" error={error}
      subtitle={`Account history and uploaded transactions for ${ws.client!.household_name}. Original values are read-only; open a row for proposed details.`}>
      <DataTable rows={rows} onRow={(r) => setOpen(r.key)} empty="No transactions in this household and account selection." columns={[
        { key: 'transaction_id', label: 'Transaction' }, { key: 'account_number', label: 'Account' },
        { key: 'description', label: 'Description', width: 240 }, { key: 'transaction_type', label: 'Type' },
        { key: 'units', label: 'Units', money: true }, { key: 'unit_price', label: 'Original Price', money: true },
        { key: 'proposed_unit_price', label: 'Proposed Price', money: true },
        { key: 'amount', label: 'Original Amount', money: true }, { key: 'proposed_amount', label: 'Proposed Amount', money: true },
        { key: 'reason', label: 'Reason', width: 260 },
      ]} />
      <RecordDrawer recordKey={open} onClose={() => setOpen(null)} />
    </Page>
  );
}
