import { Alert, Box, Button, Stack, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { DataTable } from '../../components/DataTable';
import { Facts, Notice, Page, Section, Select, Stat, StatusChip } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useAction, useApi } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';
import { when } from '../../utils/format';

export default function OverviewPage() {
  const ws = useWorkspace();
  const { data, error, reload } = useApi(`/overview?${ws.query}`);
  const batches = useApi<Row[]>('/batches');
  const action = useAction(reload);
  const analyst = hasRole('ANALYST');
  const [level, setLevel] = useState(ws.accountId ? 'account' : ws.personId ? 'person' : 'household');
  const [source, setSource] = useState('BOTH');
  const [batch, setBatch] = useState('');
  const [check, setCheck] = useState<Row>();
  const [checkError, setCheckError] = useState('');
  const [result, setResult] = useState<Row>();
  const m = data?.metrics;

  const body = {
    household_id: ws.client!.id,
    person_id: level === 'person' ? ws.personId || null : null,
    account_id: level === 'account' ? ws.accountId || null : null,
    batch_id: batch && source !== 'HISTORY' ? Number(batch) : null,
    source,
  };
  const key = JSON.stringify(body);
  useEffect(() => {
    if (!analyst) return;
    setCheck(undefined);
    setCheckError('');
    api.post('/reconciliation/preflight', body).then(setCheck).catch((e: Error) => setCheckError(e.message));
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = () => action.run(async () => setResult(await api.post('/reconciliation/run', body)), 'Reconciliation complete');
  const scopes: [string, string][] = [['household', 'Whole household'],
    ...(ws.personId ? [['person', 'Selected person'] as [string, string]] : []),
    ...(ws.accountId ? [['account', 'Selected account'] as [string, string]] : [])];
  return (
    <Page title="Dashboard" error={error} subtitle="Counts are transactions unless stated">
      <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))' }}>
        <Stat label="Existing account transactions" value={m?.existing_transactions} />
        <Stat label="Uploaded transactions" value={m?.uploaded_transactions} />
        <Stat label="Requiring review" value={m?.requiring_review} tone="warning" hint={m && `includes ${m.open_exceptions} with exceptions`} />
        <Stat label="Proposals awaiting analyst" value={m?.awaiting_analyst} tone="warning" hint={m && `${m.awaiting_analyst_with_ai} with an AI investigation`} />
        <Stat label="Unresolved proposals" value={m?.requiring_review} tone="warning" />
        <Stat label="Approved proposals" value={m?.approved} tone="success" />
        <Stat label="Transactions with open exceptions" value={m?.open_exceptions} tone="error" hint={m && `${m.exception_reasons} exception reasons`} />
        <Stat label="Import-ready changes" value={m?.import_ready} tone="success" />
      </Box>

      <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '2fr 1fr' }, alignItems: 'start' }}>
        <Section title="Run Reconciliation">
          {!analyst ? <Alert severity="info">Only an analyst can run reconciliation. Results are listed below.</Alert> : (
            <Stack spacing={1.5}>
              <Stack direction="row" flexWrap="wrap" gap={1.5} sx={{ pt: 0.5 }}>
                <Select label="Scope" value={level} options={scopes} onChange={setLevel} width={190} />
                <Select label="Transactions" value={source} onChange={setSource} width={230} options={[
                  ['BOTH', 'Uploaded and existing together'], ['UPLOADED', 'Uploaded transactions'], ['HISTORY', 'Existing account history']]} />
                {source !== 'HISTORY' && <Select label="Upload batch" value={batch} all="All pending uploads" width={230} onChange={setBatch}
                  options={(batches.data ?? []).filter((b) => b.household_id === ws.client!.id).map((b) => [String(b.id), `${b.batch_id} Â· ${b.file_name}`])} />}
              </Stack>
              {!ws.personId && !ws.accountId && <Typography variant="caption" color="text.secondary">Choose a person or account in the header to narrow the scope.</Typography>}
              {checkError && <Alert severity="error">{checkError}</Alert>}
              {check && <Facts data={check.checks.map((c: Row) => [c.check, c.detail])} />}
              {check && !check.records && <Alert severity="info">There is nothing to reconcile in this selection.</Alert>}
              <Box><Button variant="contained" size="medium" disabled={!check?.ready} onClick={run}>Run Reconciliation</Button></Box>
              {result && <Alert severity="success" action={<Button component={Link} to={`/review?run=${result.run_id}`}>View results</Button>}>
                {result.run_id}: {result.created} new, {result.updated} updated, {result.unchanged} unchanged history assessments. Running again creates no duplicates.
              </Alert>}
            </Stack>
          )}
        </Section>

      </Box>

      <Section title="Recent runs">
        <DataTable rows={data?.runs} empty="No reconciliation has been run for this household yet." columns={[
          { key: 'run_id', label: 'Run ID' }, { key: 'created_at', label: 'Date / time (UTC)', render: (r) => when(r.created_at) },
          { key: 'actor', label: 'User' }, { key: 'scope', label: 'Scope', width: 220 },
          { key: 'records_processed', label: 'Records', money: true }, { key: 'rule_matches', label: 'Rule matches', money: true },
          { key: 'ai_investigations', label: 'AI investigations', money: true }, { key: 'exceptions', label: 'Exceptions', money: true },
          { key: 'status', label: 'Status', render: (r) => <StatusChip value={r.status} /> },
          { key: 'id', label: '', render: (r) => <Button component={Link} to={`/review?run=${r.run_id}`}>View results</Button> },
        ]} />
      </Section>
      <Notice message={action.message} onClose={action.clear} />
    </Page>
  );
}
