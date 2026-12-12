import { Button, Stack } from '@mui/material';
import { useState } from 'react';
import { DataTable } from '../../components/DataTable';
import { FormDialog, Notice, Page, StatusChip } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useAction, useApi } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';

export default function NewTransactionsPage() {
  const all = useApi<Row[]>('/new-transactions');
  const { accountNumbers } = useWorkspace();
  const { error, reload } = all;
  const data = all.data?.filter((r) => accountNumbers.has(r.account_number));
  const action = useAction(reload);
  const [rejecting, setRejecting] = useState<number>();
  const decide = (id: number, name: string, comment?: string) =>
    action.run(() => api.post(`/new-transactions/${id}/action`, { action: name, comment }), 'Decision recorded');
  return (
    <Page title="New Transaction Proposals" error={error}
      subtitle="Separate economic legs from corporate actions. Each Analyst decision is audited; this never fixes an existing amount.">
      <DataTable rows={data} empty="No proposed legs. Generate them from Corporate Actions." columns={[
        { key: 'proposed_transaction_id', label: 'Proposed ID' }, { key: 'parent_transaction_id', label: 'Parent' },
        { key: 'event_id', label: 'Corporate action' }, { key: 'account_number', label: 'Account' }, { key: 'symbol', label: 'Security' },
        { key: 'effective_date', label: 'Effective' }, { key: 'transaction_type', label: 'Type' },
        { key: 'proposed_units', label: 'Units', money: true }, { key: 'proposed_unit_price', label: 'Unit price', money: true },
        { key: 'proposed_amount', label: 'Amount', money: true }, { key: 'currency', label: 'Ccy' },
        { key: 'source_reason', label: 'Reason', width: 220 }, { key: 'evidence', label: 'Evidence', width: 260 },
        { key: 'approval_status', label: 'Decision', render: (r) => <StatusChip value={r.approval_status} /> },
        { key: 'id', label: 'Actions', render: (r) => (
          <Stack direction="row" spacing={0.5}>
            {hasRole('ANALYST') && r.approval_status === 'PENDING_ANALYST' && <>
              <Button variant="contained" onClick={() => decide(r.id, 'accept')}>Accept</Button>
              <Button color="error" onClick={() => setRejecting(r.id)}>Reject</Button>
            </>}
          </Stack>) },
      ]} />
      <FormDialog open={!!rejecting} title="Reject proposed transaction" onClose={() => setRejecting(undefined)}
        fields={[{ name: 'comment', label: 'Reason', multiline: true, required: true }]}
        onSubmit={(v) => { decide(rejecting!, 'reject', v.comment); setRejecting(undefined); }} />
      <Notice message={action.message} onClose={action.clear} />
    </Page>
  );
}
