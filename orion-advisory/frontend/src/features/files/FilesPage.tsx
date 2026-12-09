import { Button, Stack } from '@mui/material';
import { Link } from 'react-router-dom';
import { DataTable } from '../../components/DataTable';
import { Notice, Page, Section, StatusChip } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useAction, useApi } from '../../hooks/useApi';
import { api } from '../../services/api';
import type { Row } from '../../types';
import { when } from '../../utils/format';

const RELEASED = ['APPROVED', 'IMPORTED', 'FAILED'];

export default function FilesPage() {
  const ws = useWorkspace();
  const batches = useApi<Row[]>('/batches');
  const imports = useApi<Row[]>('/imports');
  const action = useAction();
  const mine = batches.data?.filter((b) => b.household_id === ws.client!.id);
  const exports = imports.data?.filter((i) => (i.source_batch_id
    ? mine?.some((b) => b.id === i.source_batch_id) : ws.accounts.some((a) => a.id === i.source_account_id)));
  const get = (path: string, name: string) => <Button key={path} onClick={() => action.run(() => api.download(path, name), 'Downloaded')}>{name.split('__')[1] ?? name}</Button>;

  return (
    <Page title="Files & Exports" error={batches.error || imports.error} subtitle="Files are kept in local application storage. Nothing is sent to cloud storage.">
      <Section title="Uploads">
        <Stack direction="row" gap={1} sx={{ mb: 1 }}>
          <Button variant="contained" component={Link} to="/uploads">Upload CSV / XLSX</Button>
          {['xlsx', 'csv'].map((f) => get(`/files/template?fmt=${f}`, `upload_template__Template (${f.toUpperCase()})`))}
        </Stack>
        <DataTable rows={mine} empty="No files uploaded for this household." columns={[
          { key: 'batch_id', label: 'Batch' }, { key: 'file_name', label: 'File' }, { key: 'created_at', label: 'Uploaded (UTC)', render: (r) => when(r.created_at) },
          { key: 'total_rows', label: 'Source rows', money: true }, { key: 'duplicates', label: 'Duplicates', render: (r) => r.summary?.duplicate ?? 0 },
          { key: 'invalid', label: 'Invalid', render: (r) => r.summary?.missing_data ?? 0 },
          { key: 'id', label: 'Download', render: (r) => <Stack direction="row">
            {get(`/files/batches/${r.id}/exceptions.csv`, `${r.batch_id}__Exception report`)}
            {get(`/files/batches/${r.id}/checklist.csv`, `${r.batch_id}__Processing checklist`)}
          </Stack> }]} />
      </Section>
      <Section title="Approved exports">
        <Stack direction="row" gap={1} sx={{ mb: 1 }}>
          <Button variant="contained" component={Link} to="/custom-import">Preview and generate custom import</Button>
        </Stack>
        <DataTable rows={exports} empty="No exports yet. Only approved, eligible changes can be exported." columns={[
          { key: 'import_batch_id', label: 'Export' }, { key: 'source_batch', label: 'Source' }, { key: 'generated_at', label: 'Generated (UTC)', render: (r) => when(r.generated_at) },
          { key: 'generated_by', label: 'By' }, { key: 'approved_rows', label: 'Rows', money: true },
          { key: 'import_status', label: 'Status', render: (r) => <StatusChip value={r.import_status} /> },
          { key: 'id', label: 'Download', render: (r) => <Stack direction="row">
            {RELEASED.includes(r.import_status) && get(`/imports/${r.id}/download/import`, `${r.import_batch_id}__XLSX`)}
            {RELEASED.includes(r.import_status) && get(`/imports/${r.id}/download/import_csv`, `${r.import_batch_id}__CSV`)}
            {get(`/imports/${r.id}/download/exceptions`, `${r.import_batch_id}__Exceptions`)}
            {get(`/imports/${r.id}/download/checklist`, `${r.import_batch_id}__Checklist`)}
          </Stack> }]} />
      </Section>
      <Notice message={action.message} onClose={action.clear} />
    </Page>
  );
}
