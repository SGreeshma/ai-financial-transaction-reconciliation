import { useState } from 'react';
import { DataTable } from '../../components/DataTable';
import { Page, Section } from '../../components/common';
import { useApi } from '../../hooks/useApi';
import type { Row } from '../../types';
import { label, masked } from '../../utils/format';

export default function SecurityReferencePage() {
  const { data, error } = useApi('/master');
  const [security, setSecurity] = useState<Row>();
  const symbol = (id: number) => data?.securities.find((s: Row) => s.id === id)?.symbol;
  const prices = data?.price_references.filter((p: Row) => !security || p.security_id === security.id)
    .map((p: Row) => ({ ...p, symbol: symbol(p.security_id) }));
  return (
    <Page title="Security Reference" error={error} subtitle="Securities and reference prices. Select a security to see its prices only.">
      <DataTable rows={data?.securities} onRow={(r) => setSecurity(security?.id === r.id ? undefined : r)} columns={[
        { key: 'security_id', label: 'Security ID' }, { key: 'symbol', label: 'Symbol' }, { key: 'security_name', label: 'Description' },
        { key: 'asset_type', label: 'Asset type' }, { key: 'currency', label: 'Currency' }, { key: 'cusip', label: 'CUSIP' }, { key: 'isin', label: 'ISIN' }]} />
      <Section title={`Reference prices${security ? ` — ${security.symbol}` : ''}`}>
        <DataTable rows={prices} empty="No reference price is held for this security." columns={[
          { key: 'symbol', label: 'Symbol' }, { key: 'effective_date', label: 'Effective date' }, { key: 'reference_price', label: 'Price', money: true },
          { key: 'currency', label: 'Currency' }, { key: 'account_id', label: 'Account', render: (p) => (p.account_id ? masked(data.accounts.find((a: Row) => a.id === p.account_id)?.account_number) : 'Any') },
          { key: 'reference_source', label: 'Source' }, { key: 'approval_status', label: 'Approval', render: (p) => label(p.approval_status) }]} />
      </Section>
    </Page>
  );
}
