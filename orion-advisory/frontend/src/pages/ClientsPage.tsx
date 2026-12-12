import { Alert, Box, Button, Card, CardActionArea, Chip, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Item } from '../components/common';
import { Brand } from '../components/Brand';
import { useWorkspace } from '../context/workspace';
import { useApi } from '../hooks/useApi';
import { NAVY } from '../theme/theme';
import type { Row, Session } from '../types';
import { when } from '../utils/format';

export default function ClientsPage({ session, onSignOut }: { session: Session; onSignOut: () => void }) {
  const { data, error } = useApi<Row[]>('/clients');
  const { select } = useWorkspace();
  const navigate = useNavigate();
  const [search, setSearch] = useState('');
  const shown = data?.filter((c) => `${c.household_name} ${c.household_id} ${c.region}`.toLowerCase().includes(search.toLowerCase()));
  return (
    <Box sx={{ minHeight: '100vh' }}>
      <Box sx={{ background: '#fff', color: NAVY, px: 3, py: 1.5, display: 'flex', alignItems: 'center', gap: 2, borderBottom: 1, borderColor: 'divider' }}>
        <Brand />
        <Button href="/" size="small">← All copilots</Button>
        <Box sx={{ flex: 1 }} />
        <Typography variant="body2">{session.display_name} · {session.roles.join(', ')}</Typography>
        <Button onClick={onSignOut}>Sign out</Button>
      </Box>
      <Box sx={{ maxWidth: 1200, mx: 'auto', p: 3 }}>
        <Stack direction="row" justifyContent="space-between" alignItems="flex-end" flexWrap="wrap" gap={2} sx={{ mb: 2 }}>
          <Box>
            <Typography variant="h5">Select a client household</Typography>
            <Typography color="text.secondary">Open a workspace to reconcile its accounts. Synthetic demonstration data.</Typography>
          </Box>
          <TextField placeholder="Search name, ID or region" value={search} onChange={(e) => setSearch(e.target.value)} />
        </Stack>
        {error && <Alert severity="error">{error}</Alert>}
        {shown && !shown.length && <Alert severity="info">No household matches.</Alert>}
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'repeat(auto-fill, minmax(360px, 1fr))' }}>
          {shown?.map((c) => (
            <Card key={c.id}>
              <CardActionArea sx={{ p: 2 }} onClick={() => { select(c.id); navigate('/'); }}>
                <Stack direction="row" justifyContent="space-between" alignItems="flex-start">
                  <Box>
                    <Typography variant="h6">{c.household_name}</Typography>
                    <Typography variant="caption" color="text.secondary">{c.household_id} · {c.region ?? 'Region not set'}</Typography>
                  </Box>
                  <Chip size="small" color={c.open_exceptions ? 'error' : 'success'} variant="outlined" label={`${c.open_exceptions} open exception${c.open_exceptions === 1 ? '' : 's'}`} />
                </Stack>
                <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 1.5, mt: 2 }}>
                  <Item name="Persons / accounts">{c.persons} / {c.accounts}</Item>
                  <Item name="Total transactions">{String(c.total_transactions)}</Item>
                  <Item name="Uploads awaiting reconciliation">{String(c.uploaded_awaiting)}</Item>
                  <Item name="History needing investigation">{String(c.history_requiring_investigation)}</Item>
                  <Item name="Pending Analyst decisions">{String(c.pending_analyst_decisions)}</Item>
                  <Item name="Last reconciliation run">{c.last_run ? when(c.last_run) : 'Not run yet'}</Item>
                  <Item name="Last activity (UTC)">{c.last_activity ? when(c.last_activity) : 'No activity'}</Item>
                </Box>
                <Typography color="primary" fontWeight={650} sx={{ mt: 1.5 }}>Open workspace →</Typography>
              </CardActionArea>
            </Card>
          ))}
        </Box>
      </Box>
    </Box>
  );
}
