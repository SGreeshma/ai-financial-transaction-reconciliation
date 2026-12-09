import { Alert, Button, MenuItem, Stack, TextField } from '@mui/material';
import { useState } from 'react';
import { DataTable } from '../../components/DataTable';
import { BatchPicker, Notice, Page, Section, StatusChip } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useAction, useApi } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';

const FILES: [string, string][] = [['import', 'approved_import.xlsx'], ['import_csv', 'approved_import.csv'], ['rejected', 'rejected_rows.csv'], ['exceptions', 'exception_report.csv'],
  ['checklist', 'checklist.csv'], ['summary', 'import_summary.csv'], ['all', 'package.zip']];

export default function CustomImportPage() {
  const [batch, setBatch] = useState<number | ''>('');
  const [source, setSource] = useState<'batch' | 'history'>('batch');
  const [account, setAccount] = useState<number | ''>('');
  const ws = useWorkspace();
  const batches = useApi<Row[]>('/batches');
  const target = source === 'batch' ? batch : account;
  const preview = useApi(target ? `/imports/preview${source === 'history' ? '-history' : ''}/${target}` : null);
  const history = useApi<Row[]>('/imports');
  const mine = history.data?.filter((i) => (i.source_batch_id
    ? batches.data?.some((b) => b.id === i.source_batch_id && b.household_id === ws.client!.id)
    : ws.accounts.some((a) => a.id === i.source_account_id)));
  const action = useAction(() => { preview.reload(); history.reload(); });
  const p = target ? preview.data : undefined;
  const decide = (id: number, name: string, comment?: string) =>
    action.run(() => api.post(`/imports/${id}/action`, { action: name, comment }), 'Recorded');

  return (
    <Page title="Custom Import" error={preview.error || history.error} actions={<>
      <TextField select label="Import source" value={source} onChange={(e) => setSource(e.target.value as 'batch' | 'history')} sx={{ minWidth: 190 }}>
        <MenuItem value="batch">Upload batch</MenuItem>
        <MenuItem value="history">Account history corrections</MenuItem>
      </TextField>
      {source === 'batch' ? <BatchPicker value={batch} onChange={setBatch} /> : (
        <TextField select label="Account" value={account} onChange={(e) => setAccount(Number(e.target.value))} sx={{ minWidth: 220 }}>
          {ws.accounts.map((a: Row) => <MenuItem key={a.id} value={a.id}>{a.account_number}</MenuItem>)}
        </TextField>
      )}
    </>}
      subtitle="Preview, validate and export approved values only.">
      <Alert severity="info">
        Procedure: 1. Enter transaction ID. 2. Enter Price Table Price in Unit Price column. 3. Enter Calculated Amount Price Table in Amount column.
        4. Save. 5. Click New Import in the Custom Import tab.
      </Alert>
      {p && <Alert severity="warning">Column mapping status: {p.mapping_status}</Alert>}
      <Alert severity="info" sx={{ mb: 2 }}>
        Booked transactions are never overwritten. A price, amount or unit correction adds an <strong>Adjustment</strong>
        line (temporary ID) carrying only the differences: units = corrected − booked units (0 for a price-only fix),
        amount = approved − booked amount. Booked + adjustment = approved. A type correction is an <strong>Update</strong>
        line that changes the type only. The accounting system assigns real IDs.
      </Alert>
      <Section title={`Preview — ${p?.valid.length ?? 0} ready of ${p?.total_rows ?? 0} (${p?.total_lines ?? 0} lines)`}>
        <DataTable rows={p?.valid.flatMap((v: Row) => (v.lines as Row[]).map((line, i) => ({ id: `${v.change_id}-${i}`, ...line })))} empty="No approved rows are ready. Review the proposals in the Review Queue first."
          columns={(p?.columns ?? []).map((c: string) => ({ key: c, label: c, money: ['Unit Price', 'Amount', 'Units'].includes(c) }))} />
        {hasRole('ANALYST') && <Button sx={{ mt: 1 }} variant="contained" disabled={!p?.valid.length}
          onClick={() => action.run(() => api.post('/imports', source === 'batch' ? { batch_id: batch } : { account_id: account }), 'Import generated; ready for Analyst approval')}>
          Generate import
        </Button>}
      </Section>
      <Section title={`Rejected rows (${p?.rejected.length ?? 0})`}>
        <DataTable rows={p?.rejected} columns={[
          { key: 'source_row_number', label: 'Row' }, { key: 'transaction_id', label: 'Transaction ID' },
          { key: 'status', label: 'Status', render: (r) => <StatusChip value={r.status} /> },
          { key: 'errors', label: 'Reasons', render: (r) => r.errors.join('; ') }]} />
      </Section>
      <Section title="Import batches">
        <DataTable rows={mine} empty="Nothing has been generated for this household yet." columns={[
          { key: 'import_batch_id', label: 'Import' }, { key: 'source_batch', label: 'Source' },
          { key: 'approved_rows', label: 'Rows', money: true }, { key: 'rejected_rows', label: 'Rejected', money: true },
          { key: 'generated_by', label: 'Prepared by' }, { key: 'approved_by', label: 'Analyst decision by' },
          { key: 'import_status', label: 'Status', render: (r) => <StatusChip value={r.import_status} /> },
          { key: 'id', label: 'Actions', render: (r) => (
            <Stack direction="row" gap={0.5}>
              {hasRole('ANALYST') && r.import_status === 'GENERATED' && <>
                <Button variant="contained" onClick={() => decide(r.id, 'approve')}>Approve</Button>
                <Button color="error" onClick={() => { const c = window.prompt('Reason for rejection'); if (c) decide(r.id, 'reject', c); }}>Reject</Button>
              </>}
              {hasRole('ANALYST') && r.import_status === 'APPROVED' && <>
                <Button onClick={() => decide(r.id, 'imported')}>Record imported</Button>
                <Button color="error" onClick={() => decide(r.id, 'failed')}>Record failed</Button>
              </>}
            </Stack>) },
          { key: 'export_file_name', label: 'Download', render: (r) => (
            <Stack direction="row">
              {FILES.filter(([k]) => !k.startsWith('import') || ['APPROVED', 'IMPORTED', 'FAILED'].includes(r.import_status)).map(([kind, file]) => (
                <Button key={kind} onClick={() => action.run(() => api.download(`/imports/${r.id}/download/${kind}`, `${r.import_batch_id}_${file}`), 'Downloaded')}>{kind}</Button>
              ))}
            </Stack>) },
        ]} />
      </Section>
      <Notice message={action.message} onClose={action.clear} />
    </Page>
  );
}
