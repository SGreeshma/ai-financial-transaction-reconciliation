/** API rows. Financial values arrive as decimal strings and are never converted for calculation. */
export type Row = Record<string, any>;
export interface Session { token: string; username: string; display_name: string; roles: string[] }
