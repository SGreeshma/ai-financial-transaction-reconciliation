import { Box, Button, Drawer, IconButton, List, ListItemButton, ListItemText, ListSubheader, Toolbar, Typography, useMediaQuery } from '@mui/material';
import { useState } from 'react';
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Select } from '../components/common';
import { Brand } from '../components/Brand';
import { useWorkspace } from '../context/workspace';
import { NAVY } from '../theme/theme';
import type { Session } from '../types';

const WIDTH = 224;
const NAVIGATION: [string, string][] = [
  ['/', 'Dashboard'], ['/review', 'Review Queue'], ['/accepted', 'Accepted Transactions'], ['/transactions', 'Transactions'],
  ['/uploads', 'Upload'], ['/rules', 'Rules'], ['/securities', 'Security'], ['/traces', 'AI Traces'], ['/stats', 'Stats'],
];

export function AppLayout({ session, onSignOut }: { session: Session; onSignOut: () => void }) {
  const wide = useMediaQuery('(min-width:1000px)');
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const ws = useWorkspace();
  const hasClient = !!sessionStorage.getItem('reconciliation.client');
  if (!hasClient) return <Navigate to="/clients" replace />;

  const menu = (
    <Box sx={{ background: '#fff', color: NAVY, height: '100%', overflowY: 'auto', pb: 2, borderRight: '1px solid #DCE5EF' }}>
      <Box sx={{ px: 2, py: 1.5 }}>
        <Brand />
        <Box component="a" href="/" sx={{ display: 'block', mt: 0.5, fontSize: '0.75rem', color: '#64748B', textDecoration: 'none', '&:hover': { color: '#1d5d94' } }}>← All copilots</Box>
      </Box>
      {(['WORKSPACE', 'REFERENCE'] as const).map((group, groupIndex) => {
        const groups = [NAVIGATION.slice(0, 5), NAVIGATION.slice(5)];
        return <List key={group} dense disablePadding subheader={
          <ListSubheader sx={{ background: '#fff', color: '#64748B', lineHeight: '30px', fontSize: '0.68rem', letterSpacing: 1 }}>{group}</ListSubheader>}>
          {groups[groupIndex].map(([path, name]) => (
            <ListItemButton key={path} component={NavLink} to={path} selected={pathname === path} onClick={() => setOpen(false)}
              sx={{ py: 0.45, mx: 0.75, borderRadius: 1, '&.Mui-selected, &.Mui-selected:hover': { color: '#1d5d94', background: '#DCEEFF', boxShadow: 'inset 3px 0 0 #2878BD' } }}>
              <ListItemText primary={name} primaryTypographyProps={{ fontSize: '0.82rem' }} />
            </ListItemButton>
          ))}
        </List>;
      })}
    </Box>
  );

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <Drawer variant={wide ? 'permanent' : 'temporary'} open={wide || open} onClose={() => setOpen(false)}
        sx={{ width: wide ? WIDTH : 0, flexShrink: 0, '& .MuiDrawer-paper': { width: WIDTH, border: 0 } }}>
        {menu}
      </Drawer>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Box sx={{ position: 'sticky', top: 0, zIndex: 10, background: '#fff', borderBottom: 1, borderColor: 'divider' }}>
          <Toolbar variant="dense" sx={{ gap: 1.5, flexWrap: 'wrap', py: 0.75 }}>
            {!wide && <IconButton onClick={() => setOpen(true)} aria-label="Open menu">☰</IconButton>}
            <Box>
              <Typography fontWeight={700} lineHeight={1.2}>{ws.client?.household_name ?? '…'}</Typography>
              <Typography variant="caption" color="text.secondary">{ws.client?.household_id}</Typography>
            </Box>
            <Button variant="outlined" onClick={() => { ws.clear(); navigate('/clients'); }}>Change client</Button>
            <Select label="Person" width={170} value={ws.personId} all="All persons"
              options={ws.persons.map((p) => [p.id, p.display_name])} onChange={(v) => ws.setPerson(v ? Number(v) : '')} />
            <Select label="Account" width={170} value={ws.accountId} all="All accounts"
              options={ws.accounts.map((a) => [a.id, a.account_number])} onChange={(v) => ws.setAccount(v ? Number(v) : '')} />
            <Box sx={{ flex: 1 }} />
            <Box sx={{ textAlign: 'right' }}>
              <Typography variant="body2" lineHeight={1.2}>{session.display_name}</Typography>
              <Typography variant="caption" color="text.secondary">{session.roles.join(', ')}</Typography>
            </Box>
            <Button onClick={onSignOut}>Sign out</Button>
          </Toolbar>
        </Box>
        <Box component="main" sx={{ p: 2.5 }}>{ws.client && <Outlet key={ws.query} />}</Box>
      </Box>
    </Box>
  );
}
