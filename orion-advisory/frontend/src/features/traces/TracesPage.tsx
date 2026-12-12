import { Alert, Box, Button, Chip, Drawer, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material';
import { useState } from 'react';
import { DataTable } from '../../components/DataTable';
import { Facts, Page, Section, Select, Stat, StatusChip, unique } from '../../components/common';
import { useApi } from '../../hooks/useApi';
import type { Row } from '../../types';
import { amount, label, when } from '../../utils/format';

/** "1,234" for real tokens, "~1,234" for local-mode estimates, "—" when a local call had no output. */
const tokens = (value: unknown, estimated: boolean, output = false) =>
  estimated && output ? '—' : value == null ? '—' : `${estimated ? '~' : ''}${amount(value)}`;
const ms = (value: unknown) => (value == null ? '—' : `${amount(String(value))} ms`);
const outcome = (t: Row) => t.error_status ?? (t.mode === 'local' ? 'LOCAL' : 'OK');

/** Local traces of every AI call: total time, tokens and each timed step. */
export default function TracesPage() {
  const { data, error, reload } = useApi<Row[]>('/ai/traces');
  const [mode, setMode] = useState('');
  const [purpose, setPurpose] = useState('');
  const [open, setOpen] = useState<Row>();
  const rows = data?.filter((t) => (!mode || t.mode === mode) && (!purpose || t.purpose === purpose));
  const real = (rows ?? []).filter((t) => !t.tokens_estimated);
  const latencies = (rows ?? []).map((t) => t.latency_ms).filter((v) => v != null) as number[];
  const average = latencies.length ? Math.round(latencies.reduce((a, b) => a + b, 0) / latencies.length) : null;
  const slowest = latencies.length ? Math.max(...latencies) : null;
  const sum = (list: Row[], key: string) => list.reduce((total, t) => total + (t[key] ?? 0), 0);

  return (
    <Page title="AI Traces" error={error}
      subtitle="Every AI call, timed step by step. Bedrock calls show the tokens AWS reported; local mode calls no model, so its tokens (~) estimate the prompt that would have been sent."
      actions={<Button variant="outlined" onClick={reload}>Refresh</Button>}>
      <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'repeat(auto-fill, minmax(190px, 1fr))' }}>
        <Stat label="Traces" value={rows?.length} hint={`${real.length} with a model call`} />
        <Stat label="Average time" value={ms(average)} />
        <Stat label="Slowest" value={ms(slowest)} tone="warning" />
        <Stat label="Model tokens in / out" value={`${amount(String(sum(real, 'input_tokens')))} / ${amount(String(sum(real, 'output_tokens')))}`} hint="Bedrock only" />
        <Stat label="Failed" value={rows?.filter((t) => t.error_status).length} tone="error" />
      </Box>
      <DataTable rows={rows} onRow={setOpen} empty="No AI calls yet. Open a proposal in the Review Queue and press Ask AI."
        toolbar={<>
          <Select label="Mode" all="All modes" value={mode} options={unique(data, 'mode')} onChange={setMode} />
          <Select label="Purpose" all="All purposes" value={purpose} options={unique(data, 'purpose')} onChange={setPurpose} />
        </>}
        columns={[
          { key: 'created_at', label: 'When (UTC)', render: (t) => when(t.created_at) },
          { key: 'purpose', label: 'Purpose', render: (t) => label(t.purpose) },
          { key: 'transaction_id', label: 'Transaction' },
          { key: 'mode', label: 'Mode', render: (t) => <Chip size="small" variant="outlined" label={t.mode === 'local' ? 'Local' : 'Bedrock'} color={t.mode === 'local' ? 'default' : 'primary'} /> },
          { key: 'model_id', label: 'Model' },
          { key: 'latency_ms', label: 'Total', money: true, render: (t) => ms(t.latency_ms) },
          { key: 'input_tokens', label: 'Tokens in', money: true, render: (t) => tokens(t.input_tokens, t.tokens_estimated) },
          { key: 'output_tokens', label: 'Tokens out', money: true, render: (t) => tokens(t.output_tokens, t.tokens_estimated, true) },
          { key: 'steps', label: 'Steps', render: (t) => t.trace.length },
          { key: 'actor', label: 'User' },
          { key: 'error_status', label: 'Outcome', render: (t) => <StatusChip value={outcome(t)} /> },
        ]} />
      <TraceDrawer trace={open} onClose={() => setOpen(undefined)} />
    </Page>
  );
}

function TraceDrawer({ trace: t, onClose }: { trace?: Row; onClose: () => void }) {
  const steps: Row[] = t?.trace ?? [];
  const total = Math.max(t?.latency_ms ?? 0, ...steps.map((s) => (s.offset_ms ?? 0) + (s.ms ?? 0)), 1);
  return (
    <Drawer anchor="right" open={!!t} onClose={onClose} PaperProps={{ sx: { width: 'min(760px, 100vw)', p: 2, background: '#f6f8fb' } }}>
      {t && (
        <Stack spacing={2}>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Typography variant="h5">{label(t.purpose)} · {ms(t.latency_ms)}</Typography>
            <Button onClick={onClose}>Close</Button>
          </Box>
          {t.tokens_estimated && <Alert severity="info">Local mode: no model was called. Tokens in estimate the masked prompt that would have been sent (about 4 characters per token).</Alert>}
          <Section title="Call">
            <Facts data={[
              ['When (UTC)', when(t.created_at)], ['User', t.actor], ['Transaction', t.transaction_id],
              ['Mode / model', `${t.mode} · ${t.model_id ?? '—'}`], ['Prompt version', t.prompt_version],
              ['Tokens in / out', `${tokens(t.input_tokens, t.tokens_estimated)} / ${tokens(t.output_tokens, t.tokens_estimated, true)}`],
              ['Guardrail', label(t.guardrail_outcome)], ['Outcome', <StatusChip key="o" value={outcome(t)} />],
              ['Request ID', t.request_id],
            ]} />
          </Section>
          <Section title={`Steps (${steps.length})`}>
            {!steps.length ? <Typography variant="body2" color="text.secondary">This call was recorded before step tracing was added.</Typography> : (
              <Table size="small">
                <TableHead><TableRow>
                  <TableCell>Step</TableCell><TableCell sx={{ width: '38%' }}>Timeline</TableCell>
                  <TableCell align="right">Time</TableCell><TableCell align="right">Tokens</TableCell><TableCell>Status</TableCell>
                </TableRow></TableHead>
                <TableBody>
                  {steps.map((s, i) => (
                    <TableRow key={`${s.name}-${i}`}>
                      <TableCell>{s.name}</TableCell>
                      <TableCell>
                        <Box sx={{ position: 'relative', height: 10, background: '#e3ebf5', borderRadius: 1 }}>
                          <Box sx={{
                            position: 'absolute', top: 0, bottom: 0, borderRadius: 1, minWidth: 2,
                            left: `${((s.offset_ms ?? 0) / total) * 100}%`, width: `${((s.ms ?? 0) / total) * 100}%`,
                            background: s.status === 'OK' ? '#2878BD' : '#D9534F',
                          }} />
                        </Box>
                      </TableCell>
                      <TableCell align="right" sx={{ fontVariantNumeric: 'tabular-nums' }}>{ms(s.ms)}</TableCell>
                      <TableCell align="right" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                        {s.input_tokens == null ? '—' : `${tokens(s.input_tokens, !!s.estimated)}${s.output_tokens != null ? ` / ${amount(String(s.output_tokens))}` : ''}`}
                      </TableCell>
                      <TableCell><StatusChip value={s.status === 'OK' ? 'COMPLETE' : s.status} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </Section>
        </Stack>
      )}
    </Drawer>
  );
}
