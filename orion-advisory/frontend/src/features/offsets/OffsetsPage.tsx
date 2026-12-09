import { Alert, Button, Stack } from '@mui/material';
import { useState } from 'react';
import { DataTable } from '../../components/DataTable';
import { Facts, FormDialog, Notice, Page, Section, StatusChip } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useAction, useApi } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';
import { amount } from '../../utils/format';

export default function OffsetsPage() {
  const all = useApi<Row[]>('/offsets');
  const { accountNumbers } = useWorkspace();
  const { error, reload } = all;
  const data = all.data?.filter((g) => accountNumbers.has(g.account_number));
  const action = useAction(reload);
  const [target, setTarget] = useState<Row>();
  const decide = (id: number, name: string, comment?: string) =>
    action.run(() => api.post(`/offsets/${id}/action`, { action: name, comment }), 'Decision recorded');

  return (
    <Page title="Offset Management" error={error} subtitle="Evidence-backed full or partial offsets. A zero balance is never forced.">
      {data && !data.length && <Alert severity="info">No outstanding balances on the selected accounts.</Alert>}
      {data?.map((g) => (
        <Section key={g.group_key} title={`${g.household_id} · ${g.account_number} · ${g.symbol} · ${g.currency} · ${g.event_id ?? 'no event'} · ${g.effective_date}`}>
          <Facts data={[
            ['Total outstanding', amount(g.total_outstanding)], ['Approved offsets', amount(g.approved_offsets)],
            ['Pending offsets', amount(g.pending_offsets)], ['Residual', amount(g.residual)],
          ]} />
          <DataTable rows={g.items} columns={[
            { key: 'source_transaction_id', label: 'Supporting ID' }, { key: 'signed_amount', label: 'Signed amount', money: true },
            { key: 'source', label: 'Source' }]} />
          {!!g.offsets.length && <DataTable rows={g.offsets} columns={[
            { key: 'offset_id', label: 'Offset' }, { key: 'proposed_offset_amount', label: 'Proposed', money: true },
            { key: 'residual_amount', label: 'Residual after', money: true }, { key: 'reason', label: 'Reason', width: 180 },
            { key: 'supporting_evidence', label: 'Evidence', width: 180 }, { key: 'created_by', label: 'By' },
            { key: 'approval_status', label: 'Decision', render: (o) => <StatusChip value={o.approval_status} /> },
            { key: 'id', label: 'Actions', render: (o) => hasRole('ANALYST') && o.approval_status === 'PENDING_ANALYST' && (
              <Stack direction="row">
                <Button variant="contained" onClick={() => decide(o.id, 'approve')}>Approve</Button>
                <Button color="error" onClick={() => { const c = window.prompt('Reason for rejection'); if (c) decide(o.id, 'reject', c); }}>Reject</Button>
              </Stack>) }]} />}
          {hasRole('ANALYST') && <Button sx={{ mt: 1 }} variant="outlined" onClick={() => setTarget(g)}>Propose offset</Button>}
        </Section>
      ))}
      <FormDialog open={!!target} title="Propose offset" onClose={() => setTarget(undefined)} fields={[
        { name: 'amount', label: 'Offset amount (blank = full)' },
        { name: 'transaction_ids', label: 'Supporting transaction IDs, comma separated', required: true },
        { name: 'evidence', label: 'Supporting evidence', required: true, multiline: true },
        { name: 'reason', label: 'Reason', required: true, multiline: true },
      ]} onSubmit={(v) => {
        const group = target!.group_key;
        setTarget(undefined);
        action.run(() => api.post('/offsets', {
          group_key: group, amount: v.amount.trim() || null, evidence: v.evidence, reason: v.reason,
          transaction_ids: v.transaction_ids.split(',').map((s) => s.trim()).filter(Boolean),
        }), 'Offset proposed');
      }}>
        <Alert severity="info">Supporting IDs available: {target?.items.map((i: Row) => i.source_transaction_id).join(', ')}</Alert>
      </FormDialog>
      <Notice message={action.message} onClose={action.clear} />
    </Page>
  );
}
