import { Alert, Box, Button, Stack, Tab, Tabs, Typography } from '@mui/material';
import { useState } from 'react';
import { DataTable } from '../../components/DataTable';
import { Facts, Notice, Page, Section, StatusChip } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useAction, useApi } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';
import { amount, label } from '../../utils/format';

const TABS: [string, string][] = [['STOCK_SPLIT', 'Stock Split'], ['MERGER', 'Merger'], ['SPIN_OFF', 'Spin-off'], ['FRACTIONAL', 'Fractional Shares / Cash in Lieu']];
const hasFraction = (e: Row) => e.event_type === 'FRACTIONAL' || e.accounts.some((a: Row) => a.expected_legs.some((l: Row) => l.leg_type === 'CASH_IN_LIEU'));

export default function CorporateActionsPage() {
  const { data, error, reload } = useApi<Row[]>('/corporate-actions');
  const action = useAction(reload);
  const { accountNumbers } = useWorkspace();
  const [tab, setTab] = useState('STOCK_SPLIT');
  const events = data?.map((e): Row => ({ ...e, accounts: e.accounts.filter((a: Row) => accountNumbers.has(a.account_number)) }))
    .filter((e) => e.accounts.length && (tab === 'FRACTIONAL' ? hasFraction(e) : e.event_type === tab));
  const decide = (id: number, name: string, comment?: string) =>
    action.run(() => api.post(`/corporate-actions/${id}/action`, { action: name, comment }), 'Decision recorded');

  return (
    <Page title="Corporate Actions" error={error} subtitle="Expected economics against custodian transactions. Each event requires an Analyst decision.">
      <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable">
        {TABS.map(([key, name]) => <Tab key={key} value={key} label={name} />)}
      </Tabs>
      {events && !events.length && <Alert severity="info">No events of this kind affect the selected accounts.</Alert>}
      {events?.map((e) => (
        <Section key={e.id} title={`${e.event_id} · ${label(e.event_type)} · ${e.source_symbol}${e.target_symbol ? ` → ${e.target_symbol}` : ''}`}>
          <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" sx={{ mb: 1 }}>
            <StatusChip value={e.approval_status} />
            {hasRole('ANALYST') && <Button variant="outlined" onClick={() => action.run(async () => {
              const r = await api.post(`/corporate-actions/${e.id}/propose`);
              if (!r.created.length) throw new Error('No new rows to propose: legs are booked, already proposed, or information is missing.');
            }, 'Proposed rows created')}>Propose missing legs</Button>}
            {hasRole('ANALYST') && e.approval_status === 'PENDING_ANALYST' && <>
              <Button variant="contained" onClick={() => decide(e.id, 'accept')}>Accept event</Button>
              <Button color="error" onClick={() => { const c = window.prompt('Reason for rejection'); if (c) decide(e.id, 'reject', c); }}>Reject</Button>
            </>}
          </Stack>
          {e.has_unresolved_differences && <Alert severity="warning" sx={{ mb: 1 }}>Unresolved differences — this event is not reconciled.</Alert>}
          <Facts data={[
            ['Effective / record / payment', `${e.effective_date} / ${e.record_date} / ${e.payment_date}`],
            ['Exchange ratio', e.exchange_ratio], ['Distribution ratio', e.distribution_ratio], ['Cash per old share', e.cash_per_old_share],
            ['Allocation (fraction)', e.allocation_percentage], ['Fractional price', e.fractional_price],
            ['Evidence', `${e.source_document} · ${e.source_reference}`],
            ['Analyst decision', e.analyst_by ?? 'Pending'],
          ]} />
          {e.accounts.map((a: Row) => (
            <Box key={a.account_id} sx={{ mt: 2 }}>
              <Typography fontWeight={650}>{a.account_number} — holds {amount(a.units_held)} at {amount(a.price_before)} {a.currency}</Typography>
              <Typography variant="caption" color="text.secondary">{a.evidence}</Typography>
              {a.missing_information.map((m: string) => <Alert key={m} severity="error">{m}</Alert>)}
              <DataTable rows={a.expected_legs} columns={[
                { key: 'leg_type', label: 'Expected leg', render: (l) => label(l.leg_type) }, { key: 'symbol', label: 'Security' },
                { key: 'transaction_type', label: 'Type' }, { key: 'reason', label: 'Formula / basis', width: 220 }, { key: 'units', label: 'Expected units', money: true },
                { key: 'unit_price', label: 'Expected price', money: true }, { key: 'amount', label: 'Expected amount', money: true },
                { key: 'actual', label: 'Actual', money: true }, { key: 'difference', label: 'Difference', money: true },
                { key: 'status', label: 'Status', render: (l) => <StatusChip value={l.status} /> },
                { key: 'actual_transaction_ids', label: 'Custodian IDs', render: (l) => l.actual_transaction_ids.join(', ') || '—' }]} />
              {Object.keys(a.calculation).length > 0 && <Facts data={Object.entries(a.calculation).map(([k, v]) => [label(k), amount(v)])} />}
              <Typography sx={{ mt: 1 }} variant="body2">Actual custodian transactions{a.unexplained_actual_ids.length ? ` (unexplained: ${a.unexplained_actual_ids.join(', ')})` : ''}</Typography>
              <DataTable rows={a.actual} empty="None booked" columns={[
                { key: 'transaction_id', label: 'ID' }, { key: 'effective_date', label: 'Date' }, { key: 'symbol', label: 'Security' },
                { key: 'transaction_type', label: 'Type' }, { key: 'units', label: 'Units', money: true },
                { key: 'unit_price', label: 'Price', money: true }, { key: 'amount', label: 'Amount', money: true }]} />
            </Box>
          ))}
        </Section>
      ))}
      <Notice message={action.message} onClose={action.clear} />
    </Page>
  );
}
