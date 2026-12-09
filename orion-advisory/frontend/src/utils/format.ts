/** Group digits of a decimal string without floating-point conversion. */
export function amount(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  const text = String(value);
  const match = /^(-?)(\d+)(\.\d+)?$/.exec(text);
  if (!match) return text;
  const [, sign, whole, fraction = ''] = match;
  const trimmed = fraction.length > 3 ? fraction.replace(/0+$/, '').replace(/\.$/, '') : fraction;
  return `${sign ? '−' : ''}${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}${trimmed}`;
}
export const label = (s: unknown) => String(s ?? '—').replace(/_/g, ' ');
export const when = (s: unknown) => (s ? String(s).slice(0, 16).replace('T', ' ') : '—');
export const masked = (account: unknown) => (account ? `••••${String(account).slice(-4)}` : '—');
