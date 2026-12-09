import { Alert, Box, Button, Stack, TextField, Typography } from '@mui/material';
import { FormEvent, useState } from 'react';
import { useApi } from '../hooks/useApi';
import { Brand } from '../components/Brand';
import { api } from '../services/api';
import { NAVY } from '../theme/theme';
import type { Session } from '../types';

const FEATURES = ['Evidence-backed reconciliation', 'AI-assisted investigation', 'Deterministic financial calculations',
  'Analyst review and decisions', 'Complete audit history'];

export default function LoginPage({ onSignIn }: { onSignIn: (s: Session) => void }) {
  const demo = useApi('/auth/demo');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      onSignIn(await api.post<Session>('/auth/login', { username, password }));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };
  return (
    <Box sx={{ minHeight: '100vh', display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1.1fr 1fr' } }}>
      <Box sx={{ background: `linear-gradient(160deg, ${NAVY}, #123a6b)`, color: '#fff', p: { xs: 4, md: 8 }, display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
        <Stack direction="row" alignItems="center" sx={{ mb: 4 }}>
          <Brand inverse />
        </Stack>
        <Typography variant="h4" fontWeight={700} gutterBottom>AI Reconciliation</Typography>
        <Typography sx={{ opacity: 0.85, maxWidth: 480, mb: 3 }}>
          Reconcile account transactions, validate prices and corporate actions, and prepare approved custom imports without altering source records.
        </Typography>
        <Stack spacing={1}>
          {FEATURES.map((f) => <Typography key={f}><Box component="span" sx={{ color: '#6fa8ff', mr: 1 }}>✓</Box>{f}</Typography>)}
        </Stack>
      </Box>
      <Box sx={{ display: 'grid', placeItems: 'center', p: 3, background: '#fff' }}>
        <Box sx={{ width: '100%', maxWidth: 400 }}>
          <Button href="/" size="small" sx={{ mb: 2, ml: -1, color: '#64748B', '&:hover': { color: '#1d5d94' } }}>← Back to all copilots</Button>
          <Stack spacing={2} component="form" onSubmit={submit}>
            <Typography variant="h5">AI Reconciliation</Typography>
            {error && <Alert severity="error">{error}</Alert>}
            <TextField label="Username" value={username} onChange={(e) => setUsername(e.target.value)} autoFocus autoComplete="username" />
            <TextField label="Password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
            <Button type="submit" variant="contained" size="large" disabled={busy || !username || !password}>Sign in</Button>
          </Stack>
          {!!demo.data?.analyst && <Button sx={{ mt: 2 }} variant="outlined" fullWidth onClick={() => {
            setUsername('analyst'); setPassword(demo.data.password ?? '');
          }}>Use Analyst demo account</Button>}
        </Box>
      </Box>
    </Box>
  );
}
