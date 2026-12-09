import { Box, Typography } from '@mui/material';

export function Brand({ inverse = false }: { inverse?: boolean }) {
  return (
    <Box aria-label="AI Reconciliation" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.6, whiteSpace: 'nowrap' }}>
      <Typography component="span" sx={{ color: inverse ? '#8FC5FF' : '#2878BD', fontSize: '1.05rem', fontWeight: 800, letterSpacing: '-0.04em' }}>AI</Typography>
      <Typography component="span" sx={{ color: inverse ? '#fff' : '#172B4D', fontSize: '1.05rem', fontWeight: 700, letterSpacing: '-0.035em' }}>Reconciliation</Typography>
      <Box component="span" aria-hidden="true" sx={{ color: inverse ? '#8FC5FF' : '#2878BD', fontSize: '1.15rem', lineHeight: 1, alignSelf: 'flex-start' }}>&#10022;</Box>
    </Box>
  );
}
