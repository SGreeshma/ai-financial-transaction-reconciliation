import { DataTable } from '../../components/DataTable';
import { Page, StatusChip } from '../../components/common';
import { useApi } from '../../hooks/useApi';
import type { Row } from '../../types';

export default function RulesPage() {
  const { data, error } = useApi<Row[]>('/rules');
  return <Page title="Rules" error={error} subtitle="Versioned deterministic mappings used to propose transaction corrections. Original data is never overwritten.">
    <DataTable rows={data} empty="No rules are configured." columns={[
      { key: 'rule_code', label: 'Rule ID' }, { key: 'rule_name', label: 'Rule name' },
      { key: 'transaction_side', label: 'Side' }, { key: 'notes_pattern', label: 'Notes' },
      { key: 'target_transaction_type', label: 'Target transaction type' },
      { key: 'match_field', label: 'Conditions', render: (row) => [row.match_field, row.match_type, row.existing_transaction_type,
        row.account_number && `Account ${row.account_number}`, row.security_id && `Security ${row.security_id}`,
        row.exclusion_flag && 'Exclusion', row.manual_review_required && 'Manual review'].filter(Boolean).join(' · ') },
      { key: 'priority', label: 'Priority' }, { key: 'version', label: 'Version' },
      { key: 'active_status', label: 'Active status', render: (row) => <StatusChip value={row.active_status && row.approval_status === 'APPROVED' ? 'ACTIVE' : row.approval_status} /> },
    ]} />
  </Page>;
}
