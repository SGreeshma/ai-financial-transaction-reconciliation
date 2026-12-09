import { Alert, Box, Button, Stack, TextField } from '@mui/material';
import { useState } from 'react';
import { BatchPicker, Facts, Notice, Page, Section, Stat, StatusChip } from '../../components/common';
import { useAction, useApi } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';
import { amount, label, when } from '../../utils/format';

export default function AiObservabilityPage() {
  const health = useApi('/ai/health');
  const performance = useApi('/ai/performance');
  const action = useAction(() => { health.reload(); performance.reload(); });
  const [tested, setTested] = useState<Row>();
  const [batch, setBatch] = useState<number | ''>('');
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState<Row>();
  const [input, setInput] = useState({ monthly_transactions: '10000', percent_to_ai: '10', input_tokens: '1200', output_tokens: '200' });
  const [estimate, setEstimate] = useState<Row>();
  const h: Row | undefined = tested ?? health.data;
  const p = performance.data;

  return (
    <Page title="AI Observability" error={health.error || performance.error}
      subtitle="Amazon Bedrock and Guardrails activity. No accuracy figure is shown: there is no labelled evaluation dataset."
      actions={hasRole('ANALYST') && <Button variant="contained" onClick={() => action.run(async () => setTested(await api.post('/ai/test-connection')), 'Test finished')}>Test Bedrock connectivity</Button>}>
      <Section title="Connection (verified by the backend)">
        <Facts data={[
          ['Status', <StatusChip key="s" value={h?.status ?? 'CONNECTING'} />], ['Detail', h?.message ?? (h?.status === 'CONNECTED' ? 'A real request succeeded.' : '—')],
          ['Checked (UTC)', h && when(h.checked_at)], ['Mode', h?.mode], ['Region', h?.region], ['Model', h?.model_id ?? 'none'],
          ['Authentication configured', h?.authentication_configured == null ? 'Unknown' : h.authentication_configured ? 'Yes' : 'No'],
          ['Authentication valid', h?.authentication_valid == null ? 'Not tested' : h.authentication_valid ? 'Yes' : 'No'],
          ['Token status', label(h?.token_status)], ['Bedrock Runtime', label(h?.bedrock_runtime_status)],
          ['Model accessible', h?.model_accessible == null ? 'Not tested' : h.model_accessible ? 'Yes' : 'No'],
          ['Guardrails', h?.guardrail_configured ? `Configured, version ${h.guardrail_version}` : 'Not configured — model requests are refused'],
        ]} />
      </Section>
      <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'repeat(auto-fill, minmax(190px, 1fr))' }}>
        <Stat label="Requests completed" value={p?.completed} tone="success" />
        <Stat label="Requests failed" value={p?.failed} tone="error" />
        <Stat label="Average response" value={p?.average_latency_ms != null ? `${p.average_latency_ms} ms` : '—'} />
        <Stat label="Tokens in / out" value={p && `${amount(p.input_tokens)} / ${amount(p.output_tokens)}`} />
        <Stat label="Estimated cost" value={p?.pricing_configured ? p.estimated_cost : '—'} hint={p?.pricing_configured ? 'from entered prices' : 'prices not configured'} />
        <Stat label="Last success (UTC)" value={p?.last_success ? when(p.last_success).slice(5) : 'None'} />
      </Box>
      {hasRole('ANALYST') && (
        <Section title="Question about an upload batch">
          <Stack direction="row" flexWrap="wrap" gap={1} sx={{ pt: 0.5 }}>
            <BatchPicker value={batch} onChange={setBatch} />
            <TextField label="Question" value={question} onChange={(e) => setQuestion(e.target.value)} sx={{ minWidth: 320, flex: 1 }} />
            <Button variant="outlined" disabled={!batch || !question.trim()}
              onClick={() => action.run(async () => setAnswer(await api.post('/ai/query', { batch_id: batch, question })), 'Answered')}>Ask</Button>
          </Stack>
          {answer && <Alert severity={answer.status === 'OK' || answer.status === 'CACHED' ? 'info' : 'warning'} sx={{ mt: 1 }}>
            <b>{answer.mode === 'local' ? 'Rule-based summary (not AI): ' : ''}</b>{answer.answer}
          </Alert>}
        </Section>
      )}
      <Section title="Cost estimate">
        <Stack direction="row" flexWrap="wrap" gap={1} sx={{ pt: 0.5 }}>
          {Object.entries(input).map(([k, v]) => <TextField key={k} label={label(k)} value={v} onChange={(e) => setInput({ ...input, [k]: e.target.value })} />)}
          <Button variant="outlined" onClick={() => action.run(async () => setEstimate(await api.post('/ai/cost-estimate', {
            monthly_transactions: parseInt(input.monthly_transactions || '0', 10), percent_to_ai: input.percent_to_ai,
            input_tokens: parseInt(input.input_tokens || '0', 10), output_tokens: parseInt(input.output_tokens || '0', 10),
          })), 'Estimate updated')}>Estimate</Button>
        </Stack>
        {estimate && <>
          <Facts data={[['Monthly AI requests', amount(estimate.ai_requests)], ['Total monthly cost', amount(estimate.total_monthly_cost)], ['Cost per transaction', estimate.cost_per_transaction]]} />
          <Alert severity="info">{estimate.disclaimer}{estimate.pricing_configured ? '' : ' Prices are not configured: set them in Application Settings.'}</Alert>
        </>}
      </Section>
      <Notice message={action.message} onClose={action.clear} />
    </Page>
  );
}
