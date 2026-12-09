import { Button } from '@mui/material';
import { useState } from 'react';
import { DataTable } from '../../components/DataTable';
import { BatchPicker, FormDialog, Notice, Page, StatusChip } from '../../components/common';
import { useAction, useApi } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';
import { when } from '../../utils/format';

export default function ChecklistPage() {
  const [batch, setBatch] = useState<number | ''>('');
  const { data, error, reload } = useApi<Row[]>(batch ? `/checklist/${batch}` : null);
  const action = useAction(reload);
  const [item, setItem] = useState<Row>();
  const manual = item?.checklist_code === 'FRACTIONAL_REVIEWED';
  return (
    <Page title="Processing Checklist" error={error} actions={<>
      <Button variant="outlined" disabled={!batch} onClick={() => action.run(() => api.download(`/files/batches/${batch}/checklist.csv`, 'processing_checklist.csv'), 'Downloaded')}>Download checklist</Button>
      <BatchPicker value={batch} onChange={setBatch} />
    </>}
      subtitle="Statuses are derived from the data. Add comments and evidence to any item.">
      <DataTable rows={data} empty="Upload a scrub file for this household to create a checklist." columns={[
        { key: 'checklist_category', label: 'Category' }, { key: 'checklist_description', label: 'Item', width: 240 },
        { key: 'transaction_id', label: 'Transaction' },
        { key: 'processing_status', label: 'Status', render: (r) => <StatusChip value={r.processing_status} /> },
        { key: 'exception_reason', label: 'Exception reason', width: 260 }, { key: 'assigned_to', label: 'Owner' },
        { key: 'resolved_by', label: 'Resolved by' }, { key: 'resolved_at', label: 'At (UTC)', render: (r) => when(r.resolved_at) },
        { key: 'comment', label: 'Comment', width: 160 }, { key: 'evidence', label: 'Evidence', width: 160 },
        { key: 'id', label: '', render: (r) => hasRole('ANALYST') && <Button onClick={() => setItem(r)}>Annotate</Button> },
      ]} />
      <FormDialog open={!!item} title={item?.checklist_description ?? ''} onClose={() => setItem(undefined)} fields={[
        { name: 'comment', label: 'Comment', required: true, multiline: true },
        { name: 'evidence', label: 'Evidence', required: manual },
        ...(manual ? [{ name: 'complete', label: 'Mark complete', options: ['No', 'Yes'], initial: 'No' }] : []),
      ]} onSubmit={(v) => {
        const id = item!.id;
        setItem(undefined);
        action.run(() => api.post(`/checklist/items/${id}`, { comment: v.comment, evidence: v.evidence || null, complete: v.complete === 'Yes' }));
      }} />
      <Notice message={action.message} onClose={action.clear} />
    </Page>
  );
}
