import { Alert, Box, Button, Chip, CircularProgress, Paper, Stack, TextField, Typography } from '@mui/material';
import { ReactNode, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { StatusChip } from '../../components/common';
import { useApi } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';
import { when } from '../../utils/format';

const Block = ({ title, children }: { title: string; children: ReactNode }) => (
  <Paper sx={{ p: 1.25 }}>
    <Typography variant="body2" fontWeight={700} gutterBottom>{title}</Typography>
    {children}
  </Paper>
);

const Bullets = ({ items, ordered, empty }: { items?: string[]; ordered?: boolean; empty: string }) => items?.length ? (
  <Box component={ordered ? 'ol' : 'ul'} sx={{ m: 0, pl: 2.5 }}>
    {items.map((t) => <Typography key={t} component="li" variant="body2">{t}</Typography>)}
  </Box>
) : <Typography variant="body2" color="text.secondary">{empty}</Typography>;

/** Investigation assistant for one proposal. `ask` increments when the analyst presses "Ask AI" elsewhere. */
export function CopilotPanel({ changeId, transactionId, scenario, ask, onChanged }: {
  changeId: number; transactionId: string; scenario?: string; ask: number; onChanged: () => void;
}) {
  const health = useApi('/ai/health');
  const history = useApi<Row[]>(`/ai/investigations/${changeId}`);
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const handled = useRef(0);
  const allowed = hasRole('ANALYST');

  const send = async (text?: string) => {
    setBusy(true);
    setError('');
    try {
      await api.post(`/ai/investigate/${changeId}`, { question: text || null });
      setQuestion('');
      history.reload();
      health.reload();
      window.dispatchEvent(new Event('reconciliation:ai'));
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    if (ask > handled.current && allowed) {
      handled.current = ask;
      send();
    }
  }, [ask]); // eslint-disable-line react-hooks/exhaustive-deps

  const items = history.data ?? [];
  const latest = items[items.length - 1];
  const answer = latest?.response;
  const rules = latest?.source === 'RULE_BASED';
  const status = busy ? 'CONNECTING' : latest && latest.connection !== 'CONNECTED' ? latest.connection : health.data?.status ?? 'CONNECTING';

  return (
    <Stack spacing={1} sx={{ background: '#eef3fb', border: 1, borderColor: 'divider', borderRadius: 1, p: 1.25 }}>
      <Box>
        <Stack direction="row" justifyContent="space-between" alignItems="center">
          <Typography variant="h6">AI Copilot</Typography>
          <StatusChip value={status} />
        </Stack>
        <Typography variant="caption" color="text.secondary">{transactionId} · {scenario} · advisory only</Typography>
      </Box>
      {(error || history.error) && <Alert severity="error">{error || history.error}</Alert>}
      {busy && <Stack direction="row" spacing={1} alignItems="center"><CircularProgress size={18} /><Typography variant="body2">Investigating…</Typography></Stack>}
      {!latest && !busy && (
        <Block title="No investigation yet">
          <Typography variant="body2" gutterBottom>Ask the copilot what to check next for this transaction.</Typography>
          {allowed ? <Button variant="contained" onClick={() => send()}>Ask AI</Button> : <Typography variant="caption">Your role can read investigations but not request them.</Typography>}
        </Block>
      )}
      {rules && (
        <Alert severity="warning" action={allowed && <Button color="inherit" disabled={busy} onClick={() => send(latest.question)}>Retry AI</Button>}>
          <b>AI unavailable – investigation checklist is rule-based.</b><br />{latest.message}
        </Alert>
      )}
      {answer && (
        <>
          {latest.question && <Typography variant="body2"><b>You asked:</b> {latest.question}</Typography>}
          {answer.answer && <Alert severity="info" icon={false}>{answer.answer}</Alert>}
          <Block title="A. Possible scenario">
            <Stack direction="row" flexWrap="wrap" gap={0.5}>
              {answer.possible_scenarios.map((s: Row) => (
                <Chip key={s.scenario} size="small" color="primary" variant={s.certainty === 'likely' ? 'filled' : 'outlined'}
                  label={`${s.scenario}${s.certainty === 'likely' ? '' : ' (possible)'}`} />
              ))}
            </Stack>
          </Block>
          <Block title="B. What to do next"><Bullets ordered items={answer.next_steps} empty="No steps." /></Block>
          <Block title="Evidence found"><Bullets items={answer.evidence_found} empty="No related records were found." />
            {!!answer.evidence_transaction_ids.length && <Typography variant="caption">Relied on: {answer.evidence_transaction_ids.join(', ')}</Typography>}
          </Block>
          <Block title="C. Required / missing evidence"><Bullets items={answer.required_evidence} empty="Nothing identified as missing." /></Block>
          <Block title="D. Suggested outcome"><Typography variant="body2" fontWeight={700} color="primary">{answer.suggested_outcome}</Typography></Block>
          <Block title="E. Restrictions"><Bullets items={answer.restrictions} empty="—" /></Block>
          {!rules && answer.confidence && (
            <Block title="F. Confidence">
              <Chip size="small" color={answer.confidence === 'High' ? 'success' : answer.confidence === 'Medium' ? 'warning' : 'default'} label={answer.confidence} />
              <Typography variant="body2">{answer.confidence_reason}</Typography>
            </Block>
          )}
          {!!answer.warnings?.length && <Alert severity="warning"><Bullets items={answer.warnings} empty="" /></Alert>}
          <Typography variant="caption" color="text.secondary">
            {rules ? 'Rule-based checklist' : 'Amazon Bedrock'} · requested by {latest.actor} · {when(latest.created_at)} UTC
          </Typography>
          {latest.timing && (
            <Typography variant="caption" color="text.secondary">
              {latest.timing.latency_ms} ms · {latest.timing.tokens_estimated
                ? `~${latest.timing.input_tokens} tokens estimated (no model called)`
                : `${latest.timing.input_tokens} tokens in / ${latest.timing.output_tokens} out`}
              {' · '}<Link to="/traces">View trace</Link>
            </Typography>
          )}
        </>
      )}
      {items.length > 1 && (
        <Box component="details">
          <Typography component="summary" variant="caption" sx={{ cursor: 'pointer' }}>Earlier requests ({items.length - 1})</Typography>
          {items.slice(0, -1).reverse().map((c) => (
            <Typography key={c.id} variant="caption" display="block">
              {when(c.created_at)} · {c.actor} · {c.source === 'AI' ? 'AI' : 'rule-based'} · {c.question || 'investigation'} → {c.response.suggested_outcome}
            </Typography>
          ))}
        </Box>
      )}
      {allowed && (
        <Box component="form" onSubmit={(e) => { e.preventDefault(); if (question.trim()) send(question.trim()); }}>
          <Stack direction="row" spacing={0.5}>
            <TextField fullWidth placeholder="Ask a follow-up question" value={question} inputProps={{ maxLength: 500 }}
              onChange={(e) => setQuestion(e.target.value)} sx={{ background: '#fff' }} />
            <Button type="submit" variant="contained" disabled={busy || !question.trim()}>Ask</Button>
          </Stack>
          <Stack direction="row" spacing={1} sx={{ mt: 0.5 }}>
            <Button disabled={busy} onClick={() => send('Investigate further: what else should be checked?')}>Investigate further</Button>
          </Stack>
        </Box>
      )}
    </Stack>
  );
}
