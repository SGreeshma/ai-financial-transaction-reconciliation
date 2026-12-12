import { Box } from '@mui/material';

export function Brand() {
  return (
    <Box
      component="img"
      src={`${import.meta.env.BASE_URL}brand-mark.svg`}
      alt="AI Reconciliation"
      width={28}
      height={28}
      sx={{ display: 'block' }}
    />
  );
}
