import { Box, Button, Drawer, Stack, Typography } from '@mui/material';
import { useState } from 'react';
import { DataTable } from '../../components/DataTable';
import { Facts, Page, Section, Select, unique } from '../../components/common';
import { useApi } from '../../hooks/useApi';
import type { Row } from '../../types';
import { label, when } from '../../utils/format';

const values = (data: Row | null): [string, string][] => data
  ? Object.entries(data).map(([k, v]) => [label(k), v === null ? '—' : typeof v === 'object' ? Object.entries(v as Row).map(([a, b]) => `${label(a)}: ${typeof b === 'object' ? JSON.stringify(b) : b}`).join('\n') : String(v)])
  : [['Values', 'None recorded']];

export default function AuditPage() {
  const { data, error } = useApi<Row[]>('/audit/events');
  const [event, setEvent] = useState('');
  const [user, setUser] = useState('');
  const [open, setOpen] = useState<Row>();
  const rows = data?.filter((r) => (!event || r.event === event) && (!user || r.user === user)).map((r) => ({ ...r, id: r.event_id }));
  return (
    <Page title="Audit Trail" error={error} subtitle="Append-only history across all households. Select an event for before, proposed and approved values.">
      <DataTable rows={rows} onRow={setOpen} toolbar={<>
        <Select label="Event" width={240} all="All events" value={event} options={unique(data, 'event')} onChange={setEvent} />
        <Select label="User" all="All users" value={user} options={unique(data, 'user')} onChange={setUser} />
      </>} columns={[
        { key: 'event_id', label: 'Event ID' }, { key: 'timestamp', label: 'Timestamp (UTC)', render: (r) => when(r.timestamp) },
        { key: 'user', label: 'User' }, { key: 'role', label: 'Role' }, { key: 'event', label: 'Event', render: (r) => label(r.event) },
        { key: 'transaction_id', label: 'Transaction' }, { key: 'proposal_id', label: 'Proposal ID' }, { key: 'rule_version', label: 'Rule version' },
        { key: 'ai_request', label: 'AI request', render: (r) => (r.ai_request ? String(r.ai_request).slice(0, 12) : '—') },
        { key: 'import_batch', label: 'Import batch' },
        { key: 'event_hash', label: 'Event hash', render: (r) => (r.event_hash ? String(r.event_hash).slice(0, 12) : 'pre-dates hashing') },
      ]} />
      <Drawer anchor="right" open={!!open} onClose={() => setOpen(undefined)} PaperProps={{ sx: { width: 'min(620px, 100vw)', p: 2, background: '#f6f8fb' } }}>
        {open && (
          <Stack spacing={2}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between' }}>
              <Typography variant="h5">Event {open.event_id}</Typography>
              <Button onClick={() => setOpen(undefined)}>Close</Button>
            </Box>
            <Section title={label(open.event)}>
              <Facts data={[['When (UTC)', when(open.timestamp)], ['User / role', `${open.user} / ${open.role ?? '—'}`],
                ['Entity', `${label(open.entity_type)} ${open.entity_id}`], ['Transaction', open.transaction_id], ['Reason', open.reason],
                ['AI request', open.ai_request], ['Rule version', open.rule_version], ['Import batch', open.import_batch],
                ['Event hash (SHA-256)', open.event_hash ?? 'Recorded before hashing was introduced']]} />
            </Section>
            <Section title="Before values"><Facts data={values(open.before)} /></Section>
            <Section title="Proposed / resulting values"><Facts data={values(open.proposed)} /></Section>
            <Section title="Approved values"><Facts data={values(open.approved)} /></Section>
          </Stack>
        )}
      </Drawer>
    </Page>
  );
}
