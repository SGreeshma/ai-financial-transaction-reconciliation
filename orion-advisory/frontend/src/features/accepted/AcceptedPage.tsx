import { Alert, Chip, Stack } from '@mui/material';
import { DataTable } from '../../components/DataTable';
import { Facts, Page, Section, StatusChip } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useApi } from '../../hooks/useApi';
import type { Row } from '../../types';
import { when } from '../../utils/format';

/** Every transaction the Analyst has accepted in the selected household / person / account. Read-only. */
export default function AcceptedPage() {
  const ws = useWorkspace();
  const { data, error } = useApi<Row>(`/accepted?${ws.query}`);
  const summary = data?.summary;
  const totals = Object.entries((summary?.adjustment_total_by_currency ?? {}) as Record<string, string>)
    .map(([currency, value]) => `${value} ${currency}`).join(' · ') || '—';

  return (
    <Page title="Accepted Transactions" error={error}
      subtitle={`Everything accepted for ${ws.client!.household_name}. Booked values never change: each correction is sent to the accounting system as balancing import lines.`}>
      {summary && <Facts data={[
        ['Accepted corrections', summary.corrections],
        ['Type changes', summary.type_changes],
        ['Unit changes', summary.unit_changes],
        ['Adjustment lines', summary.adjustment_lines],
        ['Net amount change', totals],
        ['Exported', summary.exported],
        ['Not exported yet', summary.not_exported],
        ['Accepted new transactions', summary.new_transactions],
      ]} />}

      <Section title={`Accepted corrections (${data?.corrections?.length ?? 0})`}>
        <Alert severity="info" sx={{ mb: 2 }}>
          Booked records are never changed. A price, amount or unit correction adds one <strong>Adjustment</strong> line
          (ADJ-…) carrying only the differences, so booked + adjustment = accepted for both amount and units. A type
          correction is an <strong>Update</strong> line. Temporary IDs are replaced by the accounting system.
        </Alert>
        <DataTable rows={data?.corrections} empty="Nothing accepted yet in this selection. Accept proposals in the Review Queue."
          columns={[
            { key: 'transaction_id', label: 'Transaction' },
            { key: 'source', label: 'Source' },
            { key: 'account_number', label: 'Account' },
            { key: 'description', label: 'Description', width: 220 },
            { key: 'original_transaction_type', label: 'Booked Type' },
            { key: 'accepted_transaction_type', label: 'Accepted Type' },
            { key: 'units', label: 'Booked Units', money: true },
            { key: 'accepted_units', label: 'Accepted Units', money: true },
            { key: 'original_unit_price', label: 'Booked Price', money: true },
            { key: 'accepted_unit_price', label: 'Accepted Price', money: true },
            { key: 'original_amount', label: 'Booked Amount', money: true },
            { key: 'adjustment_units', label: 'Adjustment Units', money: true },
            { key: 'adjustment_amount', label: 'Adjustment Amount', money: true },
            { key: 'accepted_amount', label: 'Accepted Amount', money: true },
            { key: 'currency', label: 'Currency' },
            { key: 'import_lines', label: 'Import Lines', render: (r) => (
              <Stack direction="row" spacing={0.5}>
                {(r.import_lines as string[]).map((line) => (
                  <Chip key={line} size="small" variant="outlined"
                    label={line === 'Adjustment' ? `Adjustment ${r.adjustment_id}` : line}
                    color={line === 'Adjustment' ? 'primary' : 'default'} />
                ))}
                {r.balanced === false && <Chip size="small" color="error" label="Does not balance" />}
              </Stack>
            ) },
            { key: 'accepted_by', label: 'Accepted By' },
            { key: 'accepted_at', label: 'Accepted At', render: (r) => when(r.accepted_at) },
            { key: 'reason', label: 'Reason', width: 200 },
            { key: 'import_status', label: 'Import', render: (r) => (
              <Stack spacing={0.5}>
                <StatusChip value={r.import_status} />
                {r.import_batch && <span>{r.import_batch}</span>}
              </Stack>
            ) },
          ]} />
      </Section>

      <Section title={`Accepted new transactions (${data?.new_transactions?.length ?? 0})`}>
        <DataTable rows={data?.new_transactions} empty="No corporate-action legs accepted in this selection."
          columns={[
            { key: 'transaction_id', label: 'Proposed ID' },
            { key: 'event_id', label: 'Event' },
            { key: 'leg_type', label: 'Leg' },
            { key: 'parent_transaction_id', label: 'Parent' },
            { key: 'account_number', label: 'Account' },
            { key: 'symbol', label: 'Security' },
            { key: 'transaction_type', label: 'Type' },
            { key: 'units', label: 'Units', money: true },
            { key: 'unit_price', label: 'Price', money: true },
            { key: 'amount', label: 'Amount', money: true },
            { key: 'currency', label: 'Currency' },
            { key: 'accepted_by', label: 'Accepted By' },
            { key: 'accepted_at', label: 'Accepted At', render: (r) => when(r.accepted_at) },
            { key: 'import_status', label: 'Import', render: (r) => <StatusChip value={r.import_status} /> },
          ]} />
      </Section>
    </Page>
  );
}
