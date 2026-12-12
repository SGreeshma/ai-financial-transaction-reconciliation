import {
  Box, Checkbox, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TablePagination, TableRow,
  TableSortLabel, TextField,
} from '@mui/material';
import { ReactNode, useMemo, useState } from 'react';
import type { Row } from '../types';
import { amount } from '../utils/format';

export interface Column {
  key: string;
  label: string;
  money?: boolean;
  width?: number;
  render?: (row: Row) => ReactNode;
}

interface Props {
  rows: Row[] | undefined;
  columns: Column[];
  onRow?: (row: Row) => void;
  selected?: number[];
  onSelect?: (ids: number[]) => void;
  toolbar?: ReactNode;
  empty?: string;
  searchable?: boolean;
  /** Rows for which this returns false cannot be ticked. */
  selectable?: (row: Row) => boolean;
}

/** Search, sort and pagination over rows already loaded. */
export function DataTable({ rows, columns, onRow, selected, onSelect, toolbar, empty = 'No records', searchable = true, selectable = () => true }: Props) {
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState<{ key: string; asc: boolean }>();
  const [page, setPage] = useState(0);
  const [size, setSize] = useState(25);

  const filtered = useMemo(() => {
    const needle = search.toLowerCase();
    let result = (rows ?? []).filter(
      (r) => !needle || columns.some((c) => String(r[c.key] ?? '').toLowerCase().includes(needle)),
    );
    if (sort) {
      result = [...result].sort((a, b) =>
        String(a[sort.key] ?? '').localeCompare(String(b[sort.key] ?? ''), undefined, { numeric: true }) * (sort.asc ? 1 : -1));
    }
    return result;
  }, [rows, columns, search, sort]);

  const current = Math.min(page, Math.max(0, Math.ceil(filtered.length / size) - 1));
  const visible = filtered.slice(current * size, current * size + size);
  const toggle = (id: number) => onSelect?.(selected!.includes(id) ? selected!.filter((x) => x !== id) : [...selected!, id]);

  return (
    <Paper>
      {(searchable || toolbar) && <Box sx={{ display: 'flex', gap: 1, p: 1, alignItems: 'center', flexWrap: 'wrap' }}>
        {searchable && <TextField placeholder="Search" value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }} />}
        {toolbar}
      </Box>}
      <TableContainer sx={{ maxHeight: '62vh' }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              {onSelect && (
                <TableCell padding="checkbox">
                  <Checkbox size="small" checked={!!visible.length && visible.every((r) => selected!.includes(r.id))}
                    onChange={(e) => onSelect(e.target.checked ? visible.filter(selectable).map((r) => r.id) : [])} />
                </TableCell>
              )}
              {columns.map((c) => (
                <TableCell key={c.key} align={c.money ? 'right' : 'left'}>
                  <TableSortLabel active={sort?.key === c.key} direction={sort?.asc === false ? 'desc' : 'asc'}
                    onClick={() => setSort({ key: c.key, asc: sort?.key === c.key ? !sort.asc : true })}>
                    {c.label}
                  </TableSortLabel>
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {visible.map((r, i) => (
              <TableRow key={r.id ?? r.row_id ?? i} hover onClick={() => onRow?.(r)} sx={{ cursor: onRow ? 'pointer' : 'default' }}>
                {onSelect && (
                  <TableCell padding="checkbox" onClick={(e) => e.stopPropagation()}>
                    <Checkbox size="small" disabled={!selectable(r)} checked={selected!.includes(r.id)} onChange={() => toggle(r.id)} />
                  </TableCell>
                )}
                {columns.map((c) => (
                  <TableCell key={c.key} align={c.money ? 'right' : 'left'}
                    sx={{
                      minWidth: c.width, fontVariantNumeric: c.money ? 'tabular-nums' : undefined,
                      whiteSpace: c.width ? 'pre-wrap' : 'nowrap',
                      color: c.money && String(r[c.key] ?? '').startsWith('-') ? 'error.main' : undefined,
                    }}>
                    {c.render ? c.render(r) : c.money ? amount(r[c.key]) : (r[c.key] ?? '—') === '' ? '—' : String(r[c.key] ?? '—')}
                  </TableCell>
                ))}
              </TableRow>
            ))}
            {!visible.length && (
              <TableRow><TableCell colSpan={columns.length + 1}>{rows ? empty : 'Loading…'}</TableCell></TableRow>
            )}
          </TableBody>
        </Table>
      </TableContainer>
      <TablePagination component="div" count={filtered.length} page={current} rowsPerPage={size}
        rowsPerPageOptions={[10, 25, 50, 100]} onPageChange={(_, p) => setPage(p)}
        onRowsPerPageChange={(e) => { setSize(+e.target.value); setPage(0); }} />
    </Paper>
  );
}
