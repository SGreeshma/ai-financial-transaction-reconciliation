import {
  Alert, Box, Button, Chip, Drawer, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography,
} from '@mui/material';
import { useEffect, useState } from 'react';
import { DataTable } from '../../components/DataTable';
import { Facts, FormDialog, Notice, Section, StatusChip } from '../../components/common';
import { useAction, useApi } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';
import { amount, label, masked, when } from '../../utils/format';
import { RecordDrawer } from '../transactions/RecordDrawer';
import { CopilotPanel } from './CopilotPanel';

const LOCKED = ['PROTECTED', 'EXCLUDED', 'ZERO_VALUE', 'SKIPPED_REVERSED', 'LINKED_TO_UPLOAD'];
const TITLES: Record<string, string> = {
  accept: 'Accept', edit_accept: 'Edit and Accept', reject: 'Reject',
};
const MISSING = /^(MISSING|UNKNOWN|INVALID|CURRENCY|CALCULATED_AMOUNT|DUPLICATE|HISTORY_MISMATCH|CORPORATE_ACTION|ZERO_RECORDED|AMOUNT_VALIDATION)/;

export function ProposalDrawer({ id, row, rows, types, onClose, onChanged }: {
  id: number | null; row?: Row; rows: Row[]; types: string[]; onClose: () => void; onChanged: () => void;
}) {
  const { data, error, reload } = useApi(id ? `/workbench/${id}` : null);
  const master = useApi('/master');
  const events = useApi<Row[]>('/corporate-actions');
  const [dialog, setDialog] = useState('');
  const [ask, setAsk] = useState(0);
  const [record, setRecord] = useState<string | null>(null);
  const action = useAction(() => { reload(); onChanged(); });
  const d: Row | undefined = data && data.id === id ? data : undefined;
  useEffect(() => setAsk(0), [id]);
  // Units are entered as a positive number; the sign follows the booking.
  const unitsShown = String(d?.proposed_units ?? d?.original_units ?? '').replace(/^-/, '');
  const submit = (values: Record<string, string>) => {
    const name = dialog;
    setDialog('');
    action.run(() => api.post(`/workbench/${id}/action`, {
      action: name,
      reason: values.reason || null,
      ...(name === 'edit_accept' ? {
        proposed_transaction_type: values.type || null,
        proposed_unit_price: values.price !== d?.proposed_unit_price ? values.price || null : null,
        proposed_units: values.units !== unitsShown ? values.units || null : null,
      } : {}),
    }), TITLES[name]);
  };

  const open = d && !LOCKED.includes(d.final_status) && d.final_status !== 'APPROVED';
  const buttons: string[] = !d ? [] : [
    ...(open && hasRole('ANALYST') && d.final_status !== 'NO_ACTION' ? ['accept', 'edit_accept', 'reject'] : []),
  ];

  const calc = d?.calculation_detail ?? {};
  const security = master.data?.securities.find((s: Row) => s.security_id === d?.security_id);
  const prices = master.data?.price_references.filter((p: Row) => p.security_id === security?.id && (!p.account_id || p.account_id === d?.account_id)) ?? [];
  const uploaded = rows.filter((r) => r.source_type === 'UPLOADED' && r.id !== id && d?.account_number && r.account_number === d.account_number && r.security_id === d.security_id);
  const actions = (events.data ?? []).filter((e) => security && e.effective_date === String(d?.effective_date).slice(0, 10)
    && [e.source_security_id, e.target_security_id].includes(security.id) && e.accounts.some((a: Row) => a.account_number === d?.account_number));
  const missing = String(d?.correction_reason ?? '').split(';').map((s) => s.trim()).filter((s) => MISSING.test(s));

  const compare: [string, unknown, unknown, boolean][] = d ? [
    ['Transaction type', d.original_transaction_type, d.proposed_transaction_type, false],
    ['Units', d.original_units, d.units_corrected ? d.proposed_units : null, true],
    ['Unit price', d.original_unit_price, d.proposed_unit_price, true],
    ['Amount', d.original_amount, d.proposed_amount, true],
  ] : [];

  return (
    <Drawer anchor="right" open={!!id} onClose={onClose} PaperProps={{ sx: { width: 'min(1240px, 100vw)', background: '#f6f8fb' } }}>
      <Box sx={{ p: 2 }}>
        {error && <Alert severity="error">{error}</Alert>}
        {!d ? <Typography>Loading…</Typography> : (
          <Stack spacing={1.5}>
            <Stack direction="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" gap={1}>
              <Box>
                <Typography variant="h5">{d.transaction_id || '(no transaction ID)'}</Typography>
                <Typography variant="caption" color="text.secondary">
                  {d.source_type === 'HISTORY' ? 'Existing account history' : `Uploaded · ${d.upload_batch}`}
                  {d.linked_to_history && ' · also in account history'} · account {masked(d.account_number)} · {d.symbol || 'no security'}
                </Typography>
              </Box>
              <Stack direction="row" spacing={1}><StatusChip value={d.final_status} /><Button onClick={onClose}>Close</Button></Stack>
            </Stack>
            {d.final_status === 'NO_ACTION' && <Alert severity="success">No change required. The record passed validation and can serve as reference evidence.</Alert>}
            {LOCKED.includes(d.final_status) && <Alert severity="info">Protected – left unchanged. It cannot be edited, approved or exported.</Alert>}
            {d.final_status === 'APPROVED' && <Alert severity="success">Approved by Analyst {d.analyst_by ?? ''}. Approved values are stored separately from the source.</Alert>}
            <Stack direction="row" flexWrap="wrap" gap={1}>
              {buttons.map((b) => (
                <Button key={b} variant={b === 'accept' || b === 'edit_accept' ? 'contained' : 'outlined'}
                  color={b.includes('reject') ? 'error' : 'primary'} onClick={() => setDialog(b)}>{TITLES[b]}</Button>
              ))}
              {hasRole('ANALYST') && <Button variant="contained" color="primary" onClick={() => setAsk((n) => n + 1)}>Ask AI</Button>}
            </Stack>

            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: 'minmax(0, 1fr) 360px' }, alignItems: 'start' }}>
              <Stack spacing={1.5} sx={{ minWidth: 0 }}>
                <Section title="Transaction comparison">
                  <Table size="small">
                    <TableHead><TableRow><TableCell>Field</TableCell><TableCell align="right">Original (never changed)</TableCell><TableCell align="right">Proposed</TableCell></TableRow></TableHead>
                    <TableBody>
                      {compare.map(([name, before, after, money]) => (
                        <TableRow key={name}>
                          <TableCell>{name}</TableCell>
                          <TableCell align="right">{money ? amount(before) : String(before || '—')}</TableCell>
                          <TableCell align="right" sx={{ fontWeight: 700 }}>
                            {name === 'Units' && after == null ? <Chip size="small" variant="outlined" label="Unchanged" /> : money ? amount(after) : String(after ?? '—')}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                  <Facts data={[
                    ['Original Description', d.original_description], ['Original Notes', d.original_notes],
                    ['Reason', d.correction_reason || 'Approved mapping applied'],
                    ['Analyst', `${label(d.analyst_status)}${d.analyst_by ? ` — ${d.analyst_by}: ${d.analyst_comment ?? ''}` : ''}`],
                  ]} />
                </Section>

                <Section title="Rule and calculation (deterministic engine)">
                    <Facts data={[
                      ['Rule ID and version', d.rule ? `${d.rule_id} v${d.rule_version} — ${d.rule.rule_name}` : 'No approved rule'],
                      ['Method', label(d.calculation_method)],
                      ['Formula', calc.inputs ? '|original units| × proposed price, rounded to currency precision, signed like the original amount' : 'No calculation was made'],
                      ['Calculation', calc.inputs ? `|${amount(calc.inputs.units)}| × ${amount(calc.inputs.price)} = ${amount(calc.outputs?.amount)} ${calc.inputs.currency} (${calc.inputs.rounding})` : '—'],
                      ['Price / amount difference', `${amount(d.price_difference)} / ${amount(d.amount_difference)}`],
                      ['Price Table Price', amount(d.price_table_price)], ['Calculated Amount Price Table', amount(d.calculated_amount_price_table)],
                    ]} />
                </Section>

                <Section title="Evidence">
                  <Facts data={[
                    ['Security reference', security ? `${security.symbol} · ${security.security_name} · ${security.security_id} · ${security.currency}` : 'Not identified'],
                    ['Price evidence', [
                      ...prices.map((p: Row) => `${p.effective_date}: ${amount(p.reference_price)} ${p.currency} (${label(p.approval_status)}, ${p.reference_source})`),
                      ...(calc.consolidation?.references ?? []).map((r: Row) => `Reference ${r.transaction_id}: ${r.units} @ ${r.unit_price}`),
                      ...(calc.consolidation?.rejected ?? []).map((r: Row) => `Not eligible ${r.transaction_id}: ${r.reason}`),
                    ].join('\n') || 'No price reference held'],
                    ['Corporate-action evidence', [
                      ...actions.map((e) => `${e.event_id} (${label(e.event_type)}) · ${e.source_document} ${e.source_reference}`),
                      ...(calc.context ?? []),
                    ].join('\n') || 'None for this security and date'],
                    ['Missing evidence', missing.join('\n') || 'None recorded by the engine'],
                  ]} />
                </Section>

                <Section title="Related historical transactions (select to open)">
                    <DataTable rows={d.history} empty="No history for this account and security." onRow={(h) => setRecord(`H-${h.id}`)} columns={[
                      { key: 'effective_date', label: 'Date' }, { key: 'transaction_id', label: 'ID',
                        render: (h) => <>{h.transaction_id}{d.reference_transaction_ids?.includes(h.transaction_id) && <Chip size="small" label="price evidence" sx={{ ml: 0.5 }} />}</> },
                      { key: 'description', label: 'Description' }, { key: 'transaction_type', label: 'Type' }, { key: 'units', label: 'Units', money: true },
                      { key: 'unit_price', label: 'Price', money: true }, { key: 'amount', label: 'Amount', money: true },
                      { key: 'transaction_status', label: 'Status' }]} />
                </Section>
                <Section title="Related uploaded transactions">
                  <DataTable rows={uploaded} empty="No other uploaded rows for this account and security." columns={[
                    { key: 'transaction_id', label: 'ID' }, { key: 'effective_date', label: 'Date' }, { key: 'original_description', label: 'Description' },
                    { key: 'original_transaction_type', label: 'Type' }, { key: 'original_amount', label: 'Amount', money: true },
                    { key: 'final_status', label: 'Status', render: (r) => <StatusChip value={r.final_status} /> }]} />
                </Section>
                <Section title="Decisions and comments">
                  <Facts data={d.approvals.length
                    ? d.approvals.map((a: Row, i: number) => [`${when(a.created_at)} ${a.stage}${' '.repeat(i)}`, `${label(a.decision)} by ${a.actor}${a.comment ? `: ${a.comment}` : ''}`] as [string, string])
                    : [['History', 'No decisions yet']]} />
                </Section>
                <Box component="details">
                  <Typography component="summary" sx={{ cursor: 'pointer' }}>Original source record, as stored</Typography>
                  <Facts data={Object.entries(d.source_row as Row).map(([k, v]) => [k, v === null ? '—' : String(v)])} />
                </Box>
              </Stack>
              <CopilotPanel key={d.id} changeId={d.id} transactionId={d.transaction_id} scenario={row?.scenario} ask={ask}
                onChanged={onChanged} />
            </Box>
          </Stack>
        )}
      </Box>
      <FormDialog open={!!dialog} title={TITLES[dialog] ?? ''} onClose={() => setDialog('')} onSubmit={submit} fields={[
          ...(dialog === 'edit_accept' ? [
          { name: 'type', label: 'Proposed transaction type', options: ['', ...types], initial: d?.proposed_transaction_type ?? '' },
          { name: 'price', label: 'Proposed unit price', initial: d?.proposed_unit_price ?? '' },
          { name: 'units', label: 'Units (positive; sign follows the booking)', initial: unitsShown },
        ] : []),
        {
          name: 'reason', label: 'Reason / evidence', multiline: true,
          required: dialog === 'reject' || ['EXCEPTION', 'MANUAL_REVIEW'].includes(d?.final_status),
        },
      ]}>
        {dialog === 'edit_accept' && <Alert severity="info">Original values are read-only (booked units: {d?.original_units}). Amount is recalculated as units × price. Price, amount and unit changes are sent as an adjustment line with the differences; a type change is sent as an Update line.</Alert>}
        {dialog === 'accept' && <Alert severity="info">This saves the proposed values as approved values and records your decision. Source records are not changed.</Alert>}
        {dialog === 'edit_accept' && <Alert severity="info">Your revised proposal and decision are saved together. Amount is recalculated by the deterministic engine.</Alert>}
      </FormDialog>
      <RecordDrawer recordKey={record} onClose={() => setRecord(null)} />
      <Notice message={action.message} onClose={action.clear} />
    </Drawer>
  );
}
