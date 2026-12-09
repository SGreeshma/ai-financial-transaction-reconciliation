import { Alert, Box, Button, MenuItem, Stack, TextField } from '@mui/material';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { DataTable } from '../../components/DataTable';
import { Facts, Notice, Page, Section } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useAction, useApi } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';
import { label, when } from '../../utils/format';

export default function UploadPage() {
  const ws = useWorkspace();
  const master = useApi('/master');
  const batches = useApi<Row[]>('/batches');
  const [scope, setScope] = useState({ household: String(ws.client!.id), person: String(ws.personId || ws.persons[0]?.id || ''), account: String(ws.accountId || '') });
  const [file, setFile] = useState<File>();
  const [preview, setPreview] = useState<Row>();
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [result, setResult] = useState<Row>();
  const action = useAction(batches.reload);

  const inspect = (chosen: File, worksheet = '') => {
    setFile(chosen);
    setResult(undefined);
    action.run(async () => {
      const form = new FormData();
      form.append('file', chosen);
      form.append('worksheet', worksheet);
      const reply = await api.form<Row>('/uploads/preview', form);
      setPreview(reply);
      setMapping(Object.fromEntries(Object.entries(reply.suggested_mapping as Row).map(([k, v]) => [k, v ?? ''])));
    }, 'File read');
  };

  const process = () => action.run(async () => {
    const form = new FormData();
    form.append('file', file!);
    form.append('mapping', JSON.stringify(Object.fromEntries(Object.entries(mapping).filter(([, v]) => v))));
    form.append('household_id', scope.household);
    form.append('person_id', scope.person);
    if (scope.account) form.append('account_id', scope.account);
    form.append('worksheet', preview!.worksheet ?? '');
    setResult(await api.form<Row>('/uploads', form));
    setPreview(undefined);
  }, 'Batch processed');

  const select = (name: keyof typeof scope, title: string, options: [number, string][], optional = '') => (
    <TextField select label={title} value={options.some(([id]) => String(id) === scope[name]) ? scope[name] : ''} sx={{ minWidth: 240 }}
      onChange={(e) => setScope({ ...scope, [name]: e.target.value,
        ...(name === 'household' ? { person: '', account: '' } : name === 'person' ? { account: '' } : {}) })}>
      {optional ? <MenuItem value="">{optional}</MenuItem> : null}
      {options.map(([id, text]) => <MenuItem key={id} value={String(id)}>{text}</MenuItem>)}
    </TextField>
  );
  const data = master.data;
  const unmapped = preview?.fields.filter((f: Row) => f.required && !mapping[f.field]) ?? [];

  return (
    <Page title="Uploads" subtitle="CSV / XLSX intake. Source cells are stored exactly as read, in local storage only."
      error={master.error || batches.error}>
      {!hasRole('ANALYST') && <Alert severity="info">Only an analyst can upload files.</Alert>}
      <Section title="1. Scope and file">
        <Stack direction="row" flexWrap="wrap" gap={2} alignItems="center">
          {select('household', 'Household', data?.households.map((h: Row) => [h.id, h.household_name]) ?? [])}
          {select('person', 'Person', data?.persons.filter((p: Row) => String(p.household_id) === scope.household).map((p: Row) => [p.id, p.display_name]) ?? [])}
          {select('account', 'Account', data?.accounts.filter((a: Row) => String(a.person_id) === scope.person).map((a: Row) => [a.id, a.account_number]) ?? [], 'All accounts of person')}
          <Button variant="contained" component="label" disabled={!scope.person || !hasRole('ANALYST')}>
            Choose CSV / XLSX
            <input hidden type="file" accept=".csv,.xlsx" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) inspect(f); }} />
          </Button>
          {file && <span>{file.name}</span>}
        </Stack>
      </Section>
      {preview && (
        <>
          <Section title="2. Worksheet and column mapping">
            {preview.duplicate_of && <Alert severity="error" sx={{ mb: 2 }}>This exact file was already uploaded as {preview.duplicate_of}.</Alert>}
            {!!unmapped.length && <Alert severity="warning" sx={{ mb: 2 }}>Map required fields: {unmapped.map((f: Row) => f.label).join(', ')}</Alert>}
            {!!preview.worksheets.length && (
              <TextField select label="Worksheet" value={preview.worksheet} sx={{ mb: 2, minWidth: 240 }}
                onChange={(e) => inspect(file!, e.target.value)}>
                {preview.worksheets.map((s: string) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
              </TextField>
            )}
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))' }}>
              {preview.fields.map((f: Row) => (
                <TextField key={f.field} select label={f.label + (f.required ? ' *' : '')} value={mapping[f.field] ?? ''}
                  onChange={(e) => setMapping({ ...mapping, [f.field]: e.target.value })}>
                  <MenuItem value="">(not mapped)</MenuItem>
                  {preview.headers.map((h: string) => <MenuItem key={h} value={h}>{h}</MenuItem>)}
                </TextField>
              ))}
            </Box>
          </Section>
          <Section title={`3. Preview — first ${preview.preview.length} of ${preview.total_rows} rows`}>
            <DataTable rows={preview.preview} columns={preview.headers.map((h: string) => ({ key: h, label: h }))} />
            <Button sx={{ mt: 2 }} variant="contained" disabled={!!unmapped.length || !!preview.duplicate_of} onClick={process}>
              Run pre-checks and create batch
            </Button>
          </Section>
        </>
      )}
      {result && (
        <Section title={`Processing summary — ${result.batch_id}`}>
          <Facts data={Object.entries(result.summary as Row).map(([k, v]) => [label(k) + ' rows', String(v)])} />
          <Button component={Link} to="/review" variant="contained" sx={{ mt: 2 }}>Open Review Queue</Button>
        </Section>
      )}
      <Section title="Previous uploads and validation">
        <DataTable searchable={false} rows={batches.data?.filter((b) => b.household_id === ws.client!.id)} empty="No files uploaded for this household yet." columns={[
          { key: 'batch_id', label: 'Batch' }, { key: 'file_name', label: 'File' }, { key: 'uploaded_by', label: 'By' },
          { key: 'created_at', label: 'Uploaded (UTC)', render: (r) => when(r.created_at) },
          { key: 'total_rows', label: 'Source rows', money: true }, { key: 'valid_rows', label: 'Valid', money: true },
          { key: 'duplicate', label: 'Duplicates', render: (r) => r.summary?.duplicate ?? 0 },
          { key: 'missing', label: 'Invalid records', render: (r) => r.summary?.missing_data ?? 0 },
          { key: 'protected_rows', label: 'Protected', money: true }, { key: 'excluded_rows', label: 'Excluded', money: true },
          { key: 'exception_rows', label: 'Exception / manual', money: true }, { key: 'approved_rows', label: 'Approved', money: true },
          { key: 'import_status', label: 'Import' },
          { key: 'id', label: 'Reports', render: (r) => (
            <Stack direction="row">
              <Button onClick={() => action.run(() => api.download(`/files/batches/${r.id}/exceptions.csv`, `${r.batch_id}_exceptions.csv`), 'Downloaded')}>Exceptions</Button>
              <Button onClick={() => action.run(() => api.download(`/files/batches/${r.id}/checklist.csv`, `${r.batch_id}_checklist.csv`), 'Downloaded')}>Checklist</Button>
            </Stack>) }]} />
      </Section>
      <Notice message={action.message} onClose={action.clear} />
    </Page>
  );
}
