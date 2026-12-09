import { Alert, Button } from '@mui/material';
import { Link } from 'react-router-dom';
import { Facts, Page, Section, StatusChip } from '../../components/common';
import { DataTable } from '../../components/DataTable';
import { useWorkspace } from '../../context/workspace';
import { useApi } from '../../hooks/useApi';
import type { Row } from '../../types';
import { amount, label } from '../../utils/format';

export default function PriceConsolidationPage() {
  const { data: all, error } = useApi('/price-consolidation');
  const { accountNumbers } = useWorkspace();
  const data = all && { ...all, rows: all.rows.filter((r: Row) => accountNumbers.has(r.account_number)) };
  return (
    <Page title="Price Consolidation" error={error} subtitle="Deterministic reference pricing; the AI never chooses the method."
      actions={<Button component={Link} to="/methodologies" variant="outlined">Configure methodology</Button>}>
      {data && <Alert severity="info">
        Configured method: <b>{label(data.methodology.method)}</b> · {data.methodology.status ?? 'set by administrator'} · scope {data.matching.account_scope}
      </Alert>}
      {data && !data.rows.length && <Alert severity="warning">No consolidation targets in this selection. They come from Sell Exchange rows.</Alert>}
      {data?.rows.map((r: Row) => {
        const c = r.calculation_detail.consolidation;
        return (
          <Section key={r.id} title={`${r.transaction_id} · ${r.symbol} · ${r.effective_date}`}>
            <StatusChip value={r.final_status} />
            <Facts data={[
              ['Matching criteria', Object.entries(c.criteria).map(([k, v]) => `${label(k)}: ${Array.isArray(v) ? v.join(', ') : v}`).join('\n')],
              ['Methodology', label(c.methodology)], ['Consolidated price', c.price ? amount(c.price) : c.error],
              ['Target units', amount(r.original_units)], ['Currency', r.currency],
              ['Proposed amount', amount(r.proposed_amount)],
              ['Price difference', amount(r.price_difference)], ['Amount difference', amount(r.amount_difference)],
              ['Not eligible', c.rejected.map((x: Row) => `${x.transaction_id}: ${x.reason}`).join('\n') || 'none'],
            ]} />
            <DataTable rows={c.references} empty="No eligible reference transactions" columns={[
              { key: 'transaction_id', label: 'Reference ID' }, { key: 'units', label: 'Units', money: true },
              { key: 'unit_price', label: 'Price', money: true }, { key: 'currency', label: 'Ccy' }]} />
          </Section>
        );
      })}
    </Page>
  );
}
