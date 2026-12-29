import {open} from './db.mjs'; const {db} = await open();
console.log((await db.query(`select (select md5(string_agg(n || md5(replace(src, E'\\r', '')) || acl, ',' order by n)) from (select p.proname n, p.prosrc src, p.prosecdef::text || has_function_privilege('anon', p.oid, 'execute') || has_function_privilege('authenticated', p.oid, 'execute') acl from pg_proc p join pg_namespace s on s.oid = p.pronamespace where s.nspname in ('public','private')) x) functions,
(select count(*) from pg_proc p join pg_namespace s on s.oid = p.pronamespace where s.nspname in ('public','private')) nf,
(select md5(string_agg(table_name || column_name || data_type || coalesce(column_default, '') || is_nullable, ',' order by table_name, column_name)) from information_schema.columns where table_schema = 'public') cols,
(select md5(string_agg(tablename || policyname || qual || cmd || roles::text, ',' order by tablename)) from pg_policies where schemaname = 'public') policies`)).rows[0]); process.exit(0);
