import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper, Snackbar, Stack,
  Table, TableBody, TableCell, TableRow, TextField, Typography,
} from '@mui/material';
import { ReactNode, useEffect, useState } from 'react';
import { useWorkspace } from '../context/workspace';
import { useApi } from '../hooks/useApi';
import type { Row } from '../types';
import { label } from '../utils/format';

const TONES: Record<string, 'success' | 'warning' | 'error' | 'default' | 'info'> = {
  APPROVED: 'success', COMPLETE: 'success', MATCHED: 'success', IMPORTED: 'success', OPEN: 'info',
  NEEDS_REVIEW: 'warning', PENDING: 'warning', PENDING_ANALYST: 'warning',
  IN_PROGRESS: 'warning', MANUAL_REVIEW: 'warning', GENERATED: 'warning', DRAFT: 'warning',
  EXCEPTION: 'error', REJECTED: 'error', MISSING: 'error', DIFFERENCE: 'error', FAILED: 'error',
  PROTECTED: 'info', LINKED_TO_UPLOAD: 'info', NOT_EVALUATED: 'default', NO_ACTION: 'default',
  COMPLETED: 'success', CONNECTED: 'success', INVESTIGATED: 'success', CONNECTING: 'warning', CANCELLED: 'default',
  UNAVAILABLE: 'error', GUARDRAILS_UNAVAILABLE: 'error', REQUEST_FAILED: 'error',
  OK: 'success', LOCAL: 'default',
};

export const StatusChip = ({ value }: { value: unknown }) => (
  <Chip size="small" variant="outlined" color={TONES[String(value)] ?? 'default'} label={label(value)} />
);

export function Page({ title, subtitle, actions, error, children }: {
  title: string; subtitle?: string; actions?: ReactNode; error?: string; children: ReactNode;
}) {
  return (
    <Stack spacing={2}>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 2, flexWrap: 'wrap' }}>
        <Box>
          <Typography variant="h5">{title}</Typography>
          {subtitle && <Typography color="text.secondary">{subtitle}</Typography>}
        </Box>
        <Stack direction="row" spacing={1} alignItems="center">{actions}</Stack>
      </Box>
      {error && <Alert severity="error">{error}</Alert>}
      {children}
    </Stack>
  );
}

export const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <Paper sx={{ p: 2 }}>
    <Typography fontWeight={650} gutterBottom>{title}</Typography>
    {children}
  </Paper>
);

export const Facts = ({ data }: { data: [string, ReactNode][] }) => (
  <Table size="small">
    <TableBody>
      {data.map(([name, value]) => (
        <TableRow key={name}>
          <TableCell sx={{ color: 'text.secondary', width: 190 }}>{name}</TableCell>
          <TableCell sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{value ?? '—'}</TableCell>
        </TableRow>
      ))}
    </TableBody>
  </Table>
);

export const Notice = ({ message, onClose }: { message?: { kind: 'success' | 'error'; text: string }; onClose: () => void }) => (
  <Snackbar open={!!message} autoHideDuration={message?.kind === 'error' ? null : 3000} onClose={onClose}
    anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}>
    {message ? <Alert severity={message.kind} onClose={onClose} variant="filled">{message.text}</Alert> : undefined}
  </Snackbar>
);

export interface Field { name: string; label: string; options?: string[]; initial?: string; multiline?: boolean; required?: boolean }

export function FormDialog({ open, title, fields, onClose, onSubmit, children }: {
  open: boolean; title: string; fields: Field[]; onClose: () => void;
  onSubmit: (values: Record<string, string>) => void; children?: ReactNode;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) setValues(Object.fromEntries(fields.map((f) => [f.name, f.initial ?? ''])));
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const incomplete = fields.some((f) => f.required && !values[f.name]?.trim());
  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{title}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          {children}
          {fields.map((f) => (
            <TextField key={f.name} label={f.label + (f.required ? ' *' : '')} select={!!f.options} multiline={f.multiline}
              minRows={f.multiline ? 2 : undefined} value={values[f.name] ?? ''}
              onChange={(e) => setValues({ ...values, [f.name]: e.target.value })}>
              {f.options?.map((o) => <MenuItem key={o} value={o}>{o || '(none)'}</MenuItem>)}
            </TextField>
          ))}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={incomplete} onClick={() => onSubmit(values)}>Confirm</Button>
      </DialogActions>
    </Dialog>
  );
}

/** Upload batch selector; reports the newest batch by default. */
export function BatchPicker({ value, onChange, allowAll }: { value: number | ''; onChange: (id: number | '') => void; allowAll?: boolean }) {
  const { client } = useWorkspace();
  const all = useApi<Row[]>('/batches');
  const data = all.data?.filter((b) => b.household_id === client?.id);
  useEffect(() => {
    if (!allowAll && value === '' && data?.length) onChange(data[0].id);
  }, [data, value, allowAll, onChange]);
  return (
    <TextField select label="Upload batch" value={data ? value : ''} sx={{ minWidth: 280 }}
      onChange={(e) => onChange(e.target.value === '' ? '' : Number(e.target.value))}>
      {allowAll ? <MenuItem value="">All batches</MenuItem> : null}
      {data?.map((b) => <MenuItem key={b.id} value={b.id}>{b.batch_id} · {b.file_name}</MenuItem>)}
    </TextField>
  );
}

export function Stat({ label: name, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: 'warning' | 'error' | 'success' }) {
  return (
    <Paper sx={{ p: 1.5, borderTop: 3, borderTopColor: tone ? `${tone}.main` : 'primary.main' }}>
      <Typography variant="caption" color="text.secondary">{name}</Typography>
      <Typography sx={{ fontSize: 22, fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>{value ?? '—'}</Typography>
      {hint && <Typography variant="caption" color="text.secondary">{hint}</Typography>}
    </Paper>
  );
}

/** A label above a value, for dense comparison grids. */
export const Item = ({ name, children }: { name: string; children: ReactNode }) => (
  <Box sx={{ minWidth: 0 }}>
    <Typography variant="caption" color="text.secondary" display="block">{name}</Typography>
    <Typography variant="body2" component="div" sx={{ wordBreak: 'break-word', fontVariantNumeric: 'tabular-nums' }}>{children || '—'}</Typography>
  </Box>
);

export const Select = ({ label: name, value, onChange, options, all, width = 160 }: {
  label: string; value: string | number; onChange: (v: string) => void; options: [string | number, string][]; all?: string; width?: number;
}) => {
  const items: [string | number, string][] = all === undefined ? options : [['', all], ...options];
  // MUI fails on a value that is not among the options, which happens while they are still loading.
  const shown = items.some(([v]) => v === value) ? value : '';
  return (
    <TextField select label={name} value={shown} onChange={(e) => onChange(e.target.value)} sx={{ minWidth: width }}
      InputLabelProps={{ shrink: true }} SelectProps={{ displayEmpty: true }}>
      {items.map(([v, text]) => <MenuItem key={v} value={v}>{text}</MenuItem>)}
    </TextField>
  );
};

export const unique = (rows: Row[] | undefined, key: string): [string, string][] =>
  [...new Set((rows ?? []).map((r) => r[key]).filter(Boolean))].sort().map((v) => [String(v), label(v)]);
