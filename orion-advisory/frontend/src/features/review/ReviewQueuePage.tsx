import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material';
import { useState } from 'react';
import { DataTable } from '../../components/DataTable';
import { Notice, Page } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useAction, useApi } from '../../hooks/useApi';
import { api } from '../../services/api';
import type { Row } from '../../types';
import { ProposalDrawer } from './ProposalDrawer';

const BLOCKED = /(PROTECTED|EXCLUDED|ZERO_PRICE|ZERO_CALCULATED|REVERSED|DUPLICATE|MISSING_|INVALID_|UNKNOWN_|MISMATCH|OUTSIDE_SELECTED|CORPORATE_ACTION_)/;
const canApprove = (row: Row) => Boolean(['NEEDS_REVIEW', 'IN_PROGRESS'].includes(row.final_status)
  && row.proposed_transaction_type && row.proposed_unit_price != null && row.proposed_amount != null
  && !BLOCKED.test(String(row.correction_reason ?? '')));

export default function ReviewQueuePage() {
  const ws = useWorkspace();
  const { data, error, reload } = useApi<Row[]>(`/queue?${ws.query}`);
  const reference = useApi('/reference');
  const [selected, setSelected] = useState<number[]>([]);
  const [open, setOpen] = useState<number | null>(null);
  const [confirmBulk, setConfirmBulk] = useState(false);
  const action = useAction(() => { setSelected([]); reload(); });
  const visible = data ?? [];
  const selectedRows = visible.filter((row) => selected.includes(row.id));

  const approveSelected = async () => {
    setConfirmBulk(false);
    await action.run(async () => {
      const result = await api.post('/workbench/bulk', { ids: selected, action: 'approve' });
      if (result.failed.length) throw new Error(`${result.done.length} approved; ${result.failed.length} skipped: ${result.failed[0].error}`);
    }, `Approved ${selected.length} proposals`);
  };

  return <>
    <Page title="Review Queue" error={error}
      subtitle="Review and decide uploaded and existing transaction proposals. Original source values remain unchanged."
      actions={<>
        <Typography variant="body2" color="text.secondary">{selected.length} selected</Typography>
        <Button variant="contained" disabled={!selected.length} onClick={() => setConfirmBulk(true)}>Bulk Approve Selected</Button>
      </>}>
      {data && !data.length && <Alert severity="info">No transaction proposals are in this household and account selection.</Alert>}
      <DataTable rows={visible} selected={selected} onSelect={setSelected} selectable={canApprove} onRow={(row) => setOpen(row.id)}
        empty="No proposals match this selection. Upload a scrub or run reconciliation from Dashboard." toolbar={<Typography variant="caption">Select only eligible proposals; protected, invalid or unresolved rows are locked.</Typography>}
        columns={[
          { key: 'transaction_id', label: 'Transaction ID' }, { key: 'account_number', label: 'Account' },
          { key: 'original_description', label: 'Description', width: 210 },
          { key: 'original_transaction_type', label: 'Original Type' },
          { key: 'original_units', label: 'Units (locked)', money: true },
          { key: 'original_unit_price', label: 'Original Price', money: true },
          { key: 'proposed_unit_price', label: 'Proposed Price', money: true },
          { key: 'original_amount', label: 'Original Amount', money: true },
          { key: 'proposed_amount', label: 'Proposed Amount', money: true },
          { key: 'correction_reason', label: 'Reason', width: 210, render: (row) => row.correction_reason || (row.final_status === 'NO_ACTION' ? 'No change required' : 'Needs investigation') },
          { key: 'rule_id', label: 'Rule', render: (row) => row.rule_id ? `${row.rule_id} v${row.rule_version}` : '—' },
          { key: 'id', label: 'Action', render: (row) => <Button size="small" onClick={(event) => { event.stopPropagation(); setOpen(row.id); }}>Review</Button> },
        ]} />
      {data && !visible.some(canApprove) && !!visible.length && <Alert severity="info">No rows are eligible for bulk approval. Resolve the missing evidence or source issues in each transaction detail.</Alert>}
      <ProposalDrawer id={open} row={visible.find((row) => row.id === open)} rows={visible}
        types={reference.data?.transaction_types.map((t: Row) => t.transaction_type) ?? []}
        onClose={() => setOpen(null)} onChanged={reload} />
      <Dialog open={confirmBulk} onClose={() => setConfirmBulk(false)} maxWidth="sm" fullWidth>
        <DialogTitle>Confirm bulk approval</DialogTitle>
        <DialogContent>
          <Typography>Approve {selectedRows.length} eligible proposals for {ws.client?.household_name}? Each decision will be saved and audited individually.</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
            {selectedRows.map((row) => row.transaction_id).join(', ')}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmBulk(false)}>Cancel</Button>
          <Button variant="contained" disabled={!selectedRows.length} onClick={approveSelected}>Approve {selectedRows.length}</Button>
        </DialogActions>
      </Dialog>
    </Page>
    <Notice message={action.message} onClose={action.clear} />
  </>;
}
