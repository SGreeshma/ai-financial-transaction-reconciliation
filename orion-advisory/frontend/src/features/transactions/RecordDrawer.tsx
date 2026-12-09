import { Alert, Box, Button, Drawer, Stack, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { DataTable } from '../../components/DataTable';
import { Facts, Section, StatusChip } from '../../components/common';
import { useApi } from '../../hooks/useApi';
import { amount, label } from '../../utils/format';

/** Full details of one source record (key "H-<id>" history or "U-<id>" uploaded) and its related history. */
export function RecordDrawer({ recordKey, onClose }: { recordKey: string | null; onClose: () => void }) {
  const [key, setKey] = useState(recordKey);
  useEffect(() => setKey(recordKey), [recordKey]);
  const { data, error } = useApi(key ? `/records/${key}` : null);
  const d = data && data.record.key === key ? data : undefined;
  const r = d?.record;
  return (
    <Drawer anchor="right" open={!!recordKey} onClose={onClose} sx={{ zIndex: 1300 }}
      PaperProps={{ sx: { width: 'min(780px, 100vw)', p: 2, background: '#f6f8fb' } }}>
      {error && <Alert severity="error">{error}</Alert>}
      {!r ? <Typography>Loading…</Typography> : (
        <Stack spacing={2}>
          <Box sx={{ display: 'flex', justifyContent: 'space-between' }}>
            <Typography variant="h5">{r.transaction_id || '(no transaction ID)'}</Typography>
            <Button onClick={onClose}>Close</Button>
          </Box>
          <Section title={r.source_type === 'HISTORY' ? 'Existing account history record' : 'Uploaded record'}>
            <Facts data={[
              ['Date', r.date], ['Account', r.account_masked], ['Description', r.description], ['Notes', r.notes],
              ['Security', r.symbol], ['Transaction type', r.transaction_type], ['Units', amount(r.units)],
              ['Unit price', amount(r.unit_price)], ['Amount', amount(r.amount)], ['Currency', r.currency],
              ['Custodian', r.custodian], ['Custodian status', r.transaction_status],
              ['Reconciliation status', <StatusChip key="s" value={r.status} />], ['Exclusion', r.excluded ?? 'None'],
            ]} />
            {r.change_id && <Button component={Link} to={`/review?change=${r.change_id}`} onClick={onClose}>Open in Review Queue</Button>}
          </Section>
          {d.proposals.map((p: any) => (
            <Section key={p.id} title="Proposal (stored separately from the record above)">
              <Facts data={[['Status', label(p.final_status)], ['Proposed type', p.proposed_transaction_type],
                ['Proposed price', amount(p.proposed_unit_price)], ['Proposed amount', amount(p.proposed_amount)], ['Reason', p.correction_reason]]} />
            </Section>
          ))}
          <Section title="Related transactions (same account and security)">
            <DataTable rows={d.related} empty="No related records." onRow={(row) => setKey(row.key)} columns={[
              { key: 'date', label: 'Date' }, { key: 'transaction_id', label: 'ID' }, { key: 'source_type', label: 'Source', render: (x) => label(x.source_type) },
              { key: 'transaction_type', label: 'Type' }, { key: 'units', label: 'Units', money: true },
              { key: 'unit_price', label: 'Price', money: true }, { key: 'amount', label: 'Amount', money: true },
              { key: 'status', label: 'Status', render: (x) => <StatusChip value={x.status} /> }]} />
          </Section>
        </Stack>
      )}
    </Drawer>
  );
}
