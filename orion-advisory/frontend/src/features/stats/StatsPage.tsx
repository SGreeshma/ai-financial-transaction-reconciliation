import { Alert, Box, Button, Chip, LinearProgress, Stack, Typography } from '@mui/material';
import { useState } from 'react';
import { Notice, Page, Section, Stat } from '../../components/common';
import { useWorkspace } from '../../context/workspace';
import { useAction } from '../../hooks/useApi';
import { api, hasRole } from '../../services/api';
import type { Row } from '../../types';

const COLORS = ['#2878BD', '#E7A331', '#D74A49', '#35856B', '#7956A8', '#52657A', '#2C9BA3'];
const STATUS_COLORS: Record<string, string> = {
  APPROVED: '#35856B', NO_ACTION: '#8291A3', NEEDS_REVIEW: '#E7A331', IN_PROGRESS: '#E58B32',
  MANUAL_REVIEW: '#D77835', EXCEPTION: '#D74A49', REJECTED: '#9D3B3B', PROTECTED: '#52657A',
  EXCLUDED: '#748294', NOT_EVALUATED: '#AEB9C5',
};

function DonutChart({ data }: { data: [string, number][] }) {
  const values = data.filter(([, value]) => value > 0);
  const total = values.reduce((sum, [, value]) => sum + value, 0);
  const radius = 47;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;
  return <Stack direction="row" spacing={2} alignItems="center" flexWrap="wrap">
    <Box component="svg" viewBox="0 0 120 120" sx={{ width: 150, maxWidth: '40vw', flexShrink: 0 }} role="img" aria-label="Transaction status distribution">
      <circle cx="60" cy="60" r={radius} fill="none" stroke="#E8EDF3" strokeWidth="17" />
      {values.map(([name, value], index) => {
        const length = (value / total) * circumference;
        const circle = <circle key={name} cx="60" cy="60" r={radius} fill="none"
          stroke={STATUS_COLORS[name] ?? COLORS[index % COLORS.length]} strokeWidth="17"
          strokeDasharray={`${length} ${circumference - length}`} strokeDashoffset={-offset}
          transform="rotate(-90 60 60)" />;
        offset += length;
        return circle;
      })}
      <text x="60" y="57" textAnchor="middle" fontSize="21" fontWeight="700" fill="#17324D">{total}</text>
      <text x="60" y="72" textAnchor="middle" fontSize="8" fill="#64748B">records</text>
    </Box>
    <Stack spacing={0.6} sx={{ minWidth: 150 }}>
      {values.map(([name, value], index) => <Stack key={name} direction="row" spacing={0.8} alignItems="center">
        <Box sx={{ width: 9, height: 9, borderRadius: '50%', bgcolor: STATUS_COLORS[name] ?? COLORS[index % COLORS.length] }} />
        <Typography variant="body2" sx={{ flex: 1 }}>{name.replaceAll('_', ' ')}</Typography>
        <Typography variant="body2" fontWeight={650}>{value}</Typography>
      </Stack>)}
      {!values.length && <Typography color="text.secondary" variant="body2">No status data</Typography>}
    </Stack>
  </Stack>;
}

function BarChart({ data, color = '#2878BD', suffix = '' }: {
  data: [string, number][]; color?: string; suffix?: string;
}) {
  const values = data.filter(([, count]) => count > 0).slice(0, 7);
  const max = Math.max(...values.map(([, count]) => count), 1);
  return <Stack spacing={1.2}>
    {values.map(([name, count]) => <Box key={name}>
      <Stack direction="row" justifyContent="space-between" spacing={1} sx={{ mb: 0.35 }}>
        <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{name.replaceAll('_', ' ')}</Typography>
        <Typography variant="body2" fontWeight={700} sx={{ whiteSpace: 'nowrap' }}>{count}{suffix}</Typography>
      </Stack>
      <LinearProgress variant="determinate" value={(count / max) * 100}
        sx={{ height: 9, borderRadius: 8, backgroundColor: '#E8EDF3', '& .MuiLinearProgress-bar': { borderRadius: 8, backgroundColor: color } }} />
    </Box>)}
    {!values.length && <Typography color="text.secondary" variant="body2">No repeated values to chart</Typography>}
  </Stack>;
}

function TrendChart({ data }: { data: Row[] }) {
  const width = 700;
  const height = 190;
  const left = 44;
  const right = 18;
  const top = 16;
  const bottom = 150;
  const max = Math.max(...data.map((point) => Number(point.transactions) || 0), 1);
  const x = (index: number) => data.length <= 1 ? (left + width - right) / 2
    : left + (index / (data.length - 1)) * (width - left - right);
  const y = (value: number) => bottom - (value / max) * (bottom - top);
  const allPoints = (key: string) => data.map((point, index) => `${x(index)},${y(Number(point[key]) || 0)}`).join(' ');
  const ticks = data.length <= 6 ? data.map((_, index) => index)
    : Array.from(new Set([0, Math.round((data.length - 1) / 3), Math.round(2 * (data.length - 1) / 3), data.length - 1]));
  if (!data.length) return <Typography color="text.secondary" variant="body2">No dated transaction records for this selection.</Typography>;
  return <Box sx={{ width: '100%', overflowX: 'auto' }}>
    <Box component="svg" viewBox={`0 0 ${width} ${height}`} sx={{ width: '100%', minWidth: 420, display: 'block' }} role="img" aria-label="Transaction and flagged record trend by date">
      {[0, Math.ceil(max / 2), max].filter((value, index, values) => values.indexOf(value) === index).map((value) => <g key={value}>
        <line x1={left} x2={width - right} y1={y(value)} y2={y(value)} stroke="#E5EAF0" strokeDasharray="4 4" />
        <text x={left - 8} y={y(value) + 4} textAnchor="end" fontSize="10" fill="#778598">{value}</text>
      </g>)}
      <polyline points={allPoints('transactions')} fill="none" stroke="#2878BD" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
      <polyline points={allPoints('flagged')} fill="none" stroke="#D74A49" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
      {data.map((point, index) => <g key={point.date}>
        <circle cx={x(index)} cy={y(Number(point.transactions) || 0)} r="3.5" fill="#2878BD" />
        <circle cx={x(index)} cy={y(Number(point.flagged) || 0)} r="3.5" fill="#D74A49" />
      </g>)}
      {ticks.map((index) => <text key={data[index].date} x={x(index)} y={bottom + 20} textAnchor="middle" fontSize="10" fill="#778598">{String(data[index].date).slice(5)}</text>)}
    </Box>
    <Stack direction="row" spacing={2} justifyContent="center" sx={{ mt: 0.5 }}>
      <Stack direction="row" spacing={0.6} alignItems="center"><Box sx={{ width: 9, height: 9, borderRadius: '50%', bgcolor: '#2878BD' }} /><Typography variant="caption">Transactions</Typography></Stack>
      <Stack direction="row" spacing={0.6} alignItems="center"><Box sx={{ width: 9, height: 9, borderRadius: '50%', bgcolor: '#D74A49' }} /><Typography variant="caption">Flagged</Typography></Stack>
    </Stack>
  </Box>;
}

export default function StatsPage() {
  const ws = useWorkspace();
  const [result, setResult] = useState<Row>();
  const action = useAction();
  const run = () => action.run(async () => {
    setResult(await api.post(`/stats/analyze?${ws.query}`));
  }, 'Pattern analysis complete');
  const aggregates = result?.aggregates;
  const candidates: Row[] = aggregates?.candidate_patterns ?? [];
  const insights: Row[] = result?.insights ?? [];
  const byPattern = new Map(insights.map((insight) => [insight.pattern_id, insight]));
  const statuses = Object.entries(aggregates?.statuses ?? {}) as [string, number][];
  const issueCodes = Object.entries(aggregates?.issue_codes ?? {}) as [string, number][];
  const rules = Object.entries(aggregates?.rule_matches ?? {}) as [string, number][];
  const types = Object.entries(aggregates?.transaction_types ?? {}) as [string, number][];

  return <>
    <Page title="Stats" error={action.message?.kind === 'error' ? action.message.text : undefined}
      subtitle="Visual patterns across the selected household or account."
      actions={<Button variant="contained" disabled={!hasRole('ANALYST')} onClick={run}>Analyze patterns with AI</Button>}>
      {!hasRole('ANALYST') && <Alert severity="info">An analyst role is required to run AI pattern analysis.</Alert>}
      {!result && <Alert severity="info">Run an analysis to chart recurring issues, transaction types, statuses, and rule matches.</Alert>}
      {result && <>
        <Alert severity={result.source === 'AI' ? 'success' : 'warning'}>
          <b>{result.source === 'AI' ? 'AI analysis' : 'Database analysis'}:</b> {result.message}
          {result.ai_status && ` (status: ${result.ai_status})`}
        </Alert>
        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'repeat(auto-fill, minmax(175px, 1fr))' }}>
          <Stat label="Transaction rows" value={aggregates?.rows_analyzed ?? 0} />
          <Stat label="Recurring patterns" value={candidates.length} />
          <Stat label="Issue codes" value={issueCodes.length} />
          <Stat label="Rules matched" value={rules.length} />
        </Box>
        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 390px), 1fr))' }}>
          <Section title="Status distribution"><DonutChart data={statuses} /></Section>
          <Section title="Issues by frequency"><BarChart data={issueCodes} color="#D74A49" /></Section>
          <Section title="Most-used rules"><BarChart data={rules} color="#35856B" suffix=" matches" /></Section>
          <Section title="Transaction types"><BarChart data={types} /></Section>
          <Box sx={{ gridColumn: { lg: 'span 2' } }}><Section title="Transaction trend"><TrendChart data={aggregates?.daily_trend ?? []} /></Section></Box>
        </Box>
        <Section title="Pattern findings">
          {!candidates.length ? <Typography color="text.secondary">No repeated patterns were found in this selection. The charts above include the available records.</Typography> : (
            <Stack spacing={1.5}>
              {candidates.map((pattern) => {
                const insight = byPattern.get(pattern.pattern_id);
                return <Box key={pattern.pattern_id} sx={{ border: 1, borderColor: 'divider', borderRadius: 1, p: 1.5 }}>
                  <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap">
                    <Typography fontWeight={650}>{pattern.title}</Typography>
                    <Chip size="small" label={`${pattern.count} occurrences`} />
                  </Stack>
                  {insight && <>
                    <Typography sx={{ mt: 0.75 }}>{insight.observation}</Typography>
                    <Typography variant="body2" color="text.secondary">Suggested check: {insight.suggested_check}</Typography>
                  </>}
                </Box>;
              })}
            </Stack>
          )}
          {result.source === 'AI' && insights.length === 0 && <Typography color="text.secondary">AI found no recurring pattern to highlight. The charts still show the database counts.</Typography>}
        </Section>
        <Typography variant="caption" color="text.secondary">Charts use counts calculated from the selected client data. AI receives aggregate patterns only; it does not receive account numbers or individual transaction rows. AI findings are advisory.</Typography>
      </>}
    </Page>
    <Notice message={action.message?.kind === 'success' ? action.message : undefined} onClose={action.clear} />
  </>;
}
