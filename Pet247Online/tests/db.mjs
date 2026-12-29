// A private copy of the online database that runs inside this process. Nothing leaves the computer.
import {PGlite} from '@electric-sql/pglite'; import {readFileSync, readdirSync} from 'node:fs';
export async function open() {
  const db = new PGlite();
  await db.exec(`create role anon; create role authenticated; create schema auth; create table auth.users(id uuid primary key);
    create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.uid', true), '')::uuid $$; grant usage on schema auth to anon, authenticated; grant execute on function auth.uid() to anon, authenticated;
    alter default privileges in schema public grant all on tables to anon, authenticated;`);
  const dir = new URL('../supabase/', import.meta.url); for (const f of readdirSync(dir).filter(f => f.endsWith('.sql')).sort()) await db.exec(readFileSync(new URL(f, dir), 'utf8'));
  let q = Promise.resolve();
  const as = (uid, sql, args = []) => q = q.catch(() => {}).then(() => db.transaction(async t => { await t.query(`select set_config('request.uid', $1, true)`, [uid || '']); await t.exec(`set local role ${uid ? 'authenticated' : 'anon'}`); return (await t.query(sql, args)).rows; }));
  const rpc = async (uid, name, a = {}) => { if (!/^\w+$/.test(name)) throw Error('name'); const k = Object.keys(a); return (await as(uid, `select public.${name}(${k.map((x, i) => `"${x}" => $${i + 1}`).join(',')}) r`, k.map(x => a[x] && typeof a[x] === 'object' && !Array.isArray(a[x]) || x === 'points' ? JSON.stringify(a[x]) : a[x])))[0].r; };
  return {db, as, rpc, user: async id => db.query('insert into auth.users values($1) on conflict do nothing', [id])};
}
