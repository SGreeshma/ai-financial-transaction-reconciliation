import { createTheme } from '@mui/material/styles';

export const NAVY = '#26384A';
export const BLUE = '#2878BD';
export const BORDER = '#DCE5EF';

export const theme = createTheme({
  palette: {
    primary: { main: BLUE, light: '#4A91CF', dark: '#1d5d94' },
    secondary: { main: '#4A91CF' },
    success: { main: '#27834A' },
    warning: { main: '#D99A28' },
    error: { main: '#D9534F' },
    background: { default: '#F5F8FC', paper: '#FFFFFF' },
    divider: BORDER,
  },
  shape: { borderRadius: 6 },
  typography: {
    fontFamily: '"Segoe UI", Inter, Roboto, Arial, sans-serif', fontSize: 13,
    h5: { fontWeight: 650, fontSize: '1.25rem' }, h6: { fontWeight: 650, fontSize: '1rem' },
  },
  components: {
    MuiTableCell: { styleOverrides: {
      root: { padding: '6px 10px', borderColor: BORDER },
      head: { fontWeight: 650, background: '#EAF4FF', color: '#26384A', whiteSpace: 'nowrap', fontSize: '0.78rem' },
    } },
    MuiButton: { defaultProps: { size: 'small', disableElevation: true }, styleOverrides: { root: { textTransform: 'none', fontWeight: 600 } } },
    MuiTab: { styleOverrides: { root: { textTransform: 'none', minHeight: 40 } } },
    MuiTabs: { styleOverrides: { root: { minHeight: 40 } } },
    MuiTextField: { defaultProps: { size: 'small' } },
    MuiPaper: { defaultProps: { elevation: 0 }, styleOverrides: { root: { border: `1px solid ${BORDER}` } } },
    MuiChip: { styleOverrides: { root: { fontWeight: 600 } } },
  },
});
