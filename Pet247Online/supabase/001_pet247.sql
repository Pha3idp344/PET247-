-- Pet247 online. Every row belongs to a team (a household, shelter or walking business).
-- People can read only their own team's rows (row level security). All changes go through the functions below,
-- which check membership. The laptop has its own code, stored only as a hash.
create schema if not exists private;
revoke all on schema private from public;
grant usage on schema private to authenticated;
create sequence private.revs;

create table public.teams(id uuid primary key default gen_random_uuid(), name text not null, kind text not null default 'own', phone text not null default '',
  public_on boolean not null default false, code text not null unique default replace(gen_random_uuid()::text, '-', ''), created timestamptz not null default now());
create table public.members(team uuid references public.teams on delete cascade, user_id uuid references auth.users on delete cascade, name text not null default '',
  role text not null check (role in ('owner', 'helper')), joined timestamptz not null default now(), primary key(team, user_id));
create index on public.members(user_id);
create table public.invites(hash text primary key, team uuid not null references public.teams on delete cascade, role text not null check (role in ('owner', 'helper')),
  expires timestamptz not null default now() + interval '7 days');
create index on public.invites(team);
create table public.laptops(id uuid primary key default gen_random_uuid(), team uuid not null references public.teams on delete cascade, name text not null,
  hash text not null unique, info jsonb not null default '{}', last_seen timestamptz, created timestamptz not null default now());
create index on public.laptops(team);
create table public.pets(uid uuid primary key default gen_random_uuid(), team uuid not null references public.teams on delete cascade, data jsonb not null default '{}',
  lost_code text unique, photo_rev bigint, rev bigint not null, deleted boolean not null default false);
create index on public.pets(team, rev);
create table public.health(uid uuid primary key default gen_random_uuid(), team uuid not null references public.teams on delete cascade,
  pet uuid not null references public.pets on delete cascade, data jsonb not null default '{}', rev bigint not null, deleted boolean not null default false);
create index on public.health(team, rev);
create index on public.health(pet);
create table public.photos(pet uuid primary key references public.pets on delete cascade, team uuid not null references public.teams on delete cascade, jpg text not null);
create index on public.photos(team);
create table public.trackers(laptop uuid references public.laptops on delete cascade, id text, team uuid not null references public.teams on delete cascade,
  pet uuid references public.pets on delete set null, data jsonb not null default '{}', primary key(laptop, id));
create index on public.trackers(team);
create index on public.trackers(pet);
create table public.fixes(pet uuid references public.pets on delete cascade, ts double precision, source text, team uuid not null references public.teams on delete cascade,
  lat double precision not null, lon double precision not null, accuracy double precision, place text, primary key(pet, ts, source));
create index on public.fixes(team, ts);
create table public.steps(pet uuid references public.pets on delete cascade, day date, team uuid not null references public.teams on delete cascade, steps int not null, primary key(pet, day));
create index on public.steps(team);
create table public.alerts(id bigint generated always as identity primary key, team uuid not null references public.teams on delete cascade,
  pet uuid references public.pets on delete cascade, ts double precision not null, level text not null, kind text not null, text text not null, unique(team, ts, kind, text));
create index on public.alerts(pet);
create table public.commands(id bigint generated always as identity primary key, team uuid not null references public.teams on delete cascade,
  laptop uuid not null references public.laptops on delete cascade, tracker text not null, name text not null check (name in ('locate', 'find')),
  created timestamptz not null default now(), state text not null default 'waiting');
create index on public.commands(laptop, state);
create index on public.commands(team);
create table public.sightings(id bigint generated always as identity primary key, team uuid not null references public.teams on delete cascade,
  pet uuid not null references public.pets on delete cascade, ts timestamptz not null default now(), text text not null, contact text not null default '',
  lat double precision, lon double precision);
create index on public.sightings(pet, ts);
create index on public.sightings(team);
create table public.walks(id uuid primary key default gen_random_uuid(), team uuid not null references public.teams on delete cascade, user_id uuid references auth.users on delete set null,
  walker text not null, started timestamptz not null default now(), ended timestamptz, km real not null default 0, points jsonb not null default '[]', dogs jsonb not null);
create index on public.walks(team, started);
create index on public.walks(user_id);

-- reading: only your own team
create function private.my_teams() returns setof uuid language sql stable security definer set search_path = '' as
  $$ select team from public.members where user_id = (select auth.uid()) $$;
revoke all on function private.my_teams() from public;
grant execute on function private.my_teams() to authenticated;
do $$ declare t text; begin
  foreach t in array array['teams','members','invites','laptops','pets','health','photos','trackers','fixes','steps','alerts','commands','sightings','walks'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from anon, authenticated', t);
    if t <> 'invites' then
      execute format('create policy own_team on public.%I for select to authenticated using (%I in (select private.my_teams()))', t, case t when 'teams' then 'id' else 'team' end);
      if t <> 'laptops' then execute format('grant select on public.%I to authenticated', t); end if;
    end if;
  end loop;
end $$;
create policy nobody on public.invites for select to authenticated using (false);
grant select(id, team, name, info, last_seen, created) on public.laptops to authenticated;     -- never the hash

-- small helpers
create function private.member(t uuid, owner_only boolean default false) returns void language plpgsql stable security definer set search_path = '' as $$
begin
  if not exists(select 1 from public.members where team = t and user_id = auth.uid() and (role = 'owner' or not owner_only)) then
    raise exception '%', case when owner_only then 'Only an owner of this team can do that.' else 'You are not in this team.' end using errcode = '42501';
  end if;
end $$;
create function private.hash(s text) returns text language sql immutable set search_path = '' as $$ select encode(sha256(convert_to(s, 'utf8')), 'hex') $$;
create function private.secret() returns text language sql volatile set search_path = '' as $$ select replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '') $$;
create function private.txt(v jsonb, k text, n int) returns text language sql immutable set search_path = '' as $$ select left(btrim(coalesce(v->>k, '')), n) $$;
create function private.num(v jsonb, k text, lo numeric, hi numeric) returns numeric language plpgsql immutable set search_path = '' as $$
declare x numeric; begin x := nullif(v->>k, '')::numeric; return case when x between lo and hi then x end; exception when others then return null; end $$;
create function private.dt(v jsonb, k text) returns text language plpgsql immutable set search_path = '' as $$
begin
  if coalesce(v->>k, '') !~ '^\d{4}-\d\d-\d\d$' then return null; end if;
  return to_char(make_date(left(v->>k, 4)::int, substr(v->>k, 6, 2)::int, right(v->>k, 2)::int), 'YYYY-MM-DD');
exception when others then return null; end $$;
create function private.pick(v jsonb, k text, variadic ok text[]) returns text language sql immutable set search_path = '' as $$ select case when v->>k = any(ok) then v->>k end $$;

-- wrong values become empty instead of failing, so one bad field can never block the laptop
create function private.clean_pet(v jsonb) returns jsonb language sql immutable set search_path = '' as $$
  select jsonb_build_object('name', coalesce(nullif(private.txt(v, 'name', 80), ''), 'Dog'), 'breed', nullif(private.txt(v, 'breed', 80), ''),
    'sex', private.pick(v, 'sex', 'male', 'female'), 'born', private.dt(v, 'born'), 'weight', private.num(v, 'weight', .2, 150), 'notes', private.txt(v, 'notes', 2000),
    'neutered', private.num(v, 'neutered', 0, 1), 'food_kcal', private.num(v, 'food_kcal', 30, 900), 'goal', private.pick(v, 'goal', 'slim', 'loss'),
    'chip', private.txt(v, 'chip', 30), 'kind', coalesce(private.pick(v, 'kind', 'own', 'client', 'shelter'), 'own'), 'owner', private.txt(v, 'owner', 80),
    'owner_phone', private.txt(v, 'owner_phone', 40), 'rate', private.num(v, 'rate', 0, 10000), 'kennel', private.txt(v, 'kennel', 30), 'intake', private.dt(v, 'intake'),
    'adoption', private.pick(v, 'adoption', 'not ready', 'available', 'reserved', 'adopted'), 'story', private.txt(v, 'story', 1500), 'lost', private.num(v, 'lost', 1, 99999999999))
    || jsonb_build_object('lost_phone', private.txt(v, 'lost_phone', 40), 'lost_info', private.txt(v, 'lost_info', 300)) $$;
create function private.clean_health(v jsonb) returns jsonb language sql stable set search_path = '' as $$
  select jsonb_build_object('day', coalesce(private.dt(v, 'day'), to_char(now(), 'YYYY-MM-DD')), 'kind', coalesce(private.pick(v, 'kind', 'weight', 'vaccine', 'medicine', 'vet visit', 'symptom', 'note'), 'note'),
    'value', private.num(v, 'value', .2, 150), 'note', private.txt(v, 'note', 500), 'due', private.dt(v, 'due'), 'repeat_days', private.num(v, 'repeat_days', 1, 1500)) $$;

-- Each change gets a rising number. The lock makes numbers appear in order, so a laptop never skips one.
create function private.stamp() returns trigger language plpgsql security definer set search_path = '' as $$
begin
  perform pg_advisory_xact_lock(hashtextextended(new.team::text, 0));
  if new.deleted then new.data := '{}';
  elsif tg_table_name = 'pets' then new.data := private.clean_pet(new.data);
  else new.data := private.clean_health(new.data); end if;
  if tg_table_name = 'pets' then
    if new.data->>'lost' is null then new.lost_code := null; elsif new.lost_code is null then new.lost_code := replace(gen_random_uuid()::text, '-', ''); end if;
  end if;
  new.rev := nextval('private.revs');
  return new;
end $$;
create trigger stamp before insert or update on public.pets for each row execute function private.stamp();
create trigger stamp before insert or update on public.health for each row execute function private.stamp();
create function private.drop_pet(p uuid) returns void language plpgsql set search_path = '' as $$
begin
  delete from public.fixes where pet = p; delete from public.steps where pet = p; delete from public.photos where pet = p;
  delete from public.alerts where pet = p; delete from public.sightings where pet = p; update public.trackers set pet = null where pet = p;
  update public.health set deleted = true where pet = p and not deleted;
  update public.pets set deleted = true, photo_rev = null where uid = p and not deleted;
end $$;
create function private.pet_team(p uuid, owner_only boolean default false) returns uuid language plpgsql stable security definer set search_path = '' as $$
declare t uuid; begin
  select team into t from public.pets where uid = p and not deleted;
  if t is null then raise exception 'That dog is no longer here.'; end if;
  perform private.member(t, owner_only); return t;
end $$;
create function private.weigh(p uuid) returns void language sql set search_path = '' as $$
  update public.pets set data = data || jsonb_build_object('weight', w.v) from (select data->'value' v from public.health where pet = p and not deleted and data->>'kind' = 'weight'
    and data->>'value' is not null order by data->>'day' desc, rev desc limit 1) w where uid = p and data->'weight' is distinct from w.v $$;

-- teams, people, laptops
create function public.create_team(name text, kind text, my_name text) returns uuid language plpgsql security definer set search_path = '' as $$
declare t uuid; begin
  if auth.uid() is null then raise exception 'Please sign in.'; end if;
  if (select count(*) from public.members where user_id = auth.uid()) >= 5 then raise exception 'You are already in 5 teams.'; end if;
  insert into public.teams(name, kind) values(coalesce(nullif(left(btrim($1), 80), ''), 'My dogs'), case when $2 in ('own', 'client', 'shelter') then $2 else 'own' end) returning id into t;
  insert into public.members(team, user_id, name, role) values(t, auth.uid(), left(btrim(coalesce($3, '')), 60), 'owner'); return t;
end $$;
create function public.save_team(team uuid, name text, phone text, public_on boolean) returns void language plpgsql security definer set search_path = '' as $$
begin perform private.member($1, true);
  update public.teams t set name = coalesce(nullif(left(btrim($2), 80), ''), t.name), phone = left(btrim(coalesce($3, '')), 40), public_on = coalesce($4, false) where t.id = $1; end $$;
create function public.delete_team(team uuid) returns void language plpgsql security definer set search_path = '' as $$
begin perform private.member($1, true); delete from public.teams t where t.id = $1; end $$;
create function public.new_invite(team uuid, role text) returns text language plpgsql security definer set search_path = '' as $$
declare s text := private.secret(); begin perform private.member($1, true);
  delete from public.invites i where i.expires < now() or (i.team = $1 and (select count(*) from public.invites j where j.team = $1) >= 20);
  insert into public.invites(hash, team, role) values(private.hash(s), $1, $2); return s; end $$;
create function public.join_team(code text, my_name text) returns uuid language plpgsql security definer set search_path = '' as $$
declare i public.invites; begin
  if auth.uid() is null then raise exception 'Please sign in.'; end if;
  delete from public.invites where hash = private.hash(btrim($1)) and expires > now() returning * into i;
  if i.team is null then raise exception 'This invitation is used up or expired. Ask for a new one.'; end if;
  insert into public.members(team, user_id, name, role) values(i.team, auth.uid(), left(btrim(coalesce($2, '')), 60), i.role) on conflict do nothing; return i.team;
end $$;
create function public.remove_member(team uuid, person uuid) returns void language plpgsql security definer set search_path = '' as $$
begin perform private.member($1, $2 is distinct from auth.uid());
  perform 1 from public.teams t where t.id = $1 for update;
  if not exists(select 1 from public.members m where m.team = $1 and m.role = 'owner' and m.user_id <> $2) then raise exception 'A team needs at least one owner.'; end if;
  delete from public.members m where m.team = $1 and m.user_id = $2; end $$;
create function public.new_laptop(team uuid, name text) returns text language plpgsql security definer set search_path = '' as $$
declare s text := private.secret(); begin perform private.member($1, true);
  if (select count(*) from public.laptops l where l.team = $1) >= 10 then raise exception 'Remove an old laptop first.'; end if;
  insert into public.laptops(team, name, hash) values($1, coalesce(nullif(left(btrim($2), 60), ''), 'Laptop'), private.hash(s)); return s; end $$;
create function public.remove_laptop(laptop uuid) returns void language plpgsql security definer set search_path = '' as $$
begin perform private.member((select team from public.laptops where id = $1), true); delete from public.laptops where id = $1; end $$;

-- dogs and care
create function public.save_pet(team uuid, pet uuid, changes jsonb) returns uuid language plpgsql security definer set search_path = '' as $$
declare u uuid := $2; begin
  if u is null then perform private.member($1);
    if (select count(*) from public.pets p where p.team = $1 and not p.deleted) >= 1000 then raise exception 'This team has reached 1000 dogs.'; end if;
    insert into public.pets(team, data) values($1, $3 - 'lost') returning uid into u;
    if private.num($3, 'weight', .2, 150) is not null then
      insert into public.health(team, pet, data) values($1, u, jsonb_build_object('day', $3->>'today', 'kind', 'weight', 'value', $3->'weight')); end if;
  else perform private.pet_team(u);
    if private.num($3, 'weight', .2, 150) is distinct from (select (data->>'weight')::numeric from public.pets where uid = u) and private.num($3, 'weight', .2, 150) is not null then
      insert into public.health(team, pet, data) select p.team, u, jsonb_build_object('day', $3->>'today', 'kind', 'weight', 'value', $3->'weight') from public.pets p where uid = u; end if;
    update public.pets set data = data || ($3 - 'lost') where uid = u;
  end if; return u; end $$;
create function public.delete_pet(pet uuid) returns void language plpgsql security definer set search_path = '' as $$
begin perform private.pet_team($1, true); perform private.drop_pet($1); end $$;
create function public.set_photo(pet uuid, jpg text) returns void language plpgsql security definer set search_path = '' as $$
declare t uuid := private.pet_team($1); begin
  if $2 !~ '^/9j/[A-Za-z0-9+/]+=*$' or length($2) > 800000 then raise exception 'That is not a JPEG photo, or it is too large.'; end if;
  insert into public.photos values($1, t, $2) on conflict on constraint photos_pkey do update set jpg = excluded.jpg;
  update public.pets set photo_rev = nextval('private.revs') where uid = $1; end $$;
create function public.set_lost(pet uuid, on_ boolean, phone text, info text) returns void language plpgsql security definer set search_path = '' as $$
declare t uuid := private.pet_team($1); d jsonb; n text; begin
  select data into d from public.pets where uid = $1 for update; n := d->>'name';
  if $2 <> (d->>'lost' is not null) then insert into public.alerts(team, pet, ts, level, kind, text)
    values(t, $1, extract(epoch from clock_timestamp()), case when $2 then 'critical' else 'info' end, 'lost-online', n || ' is marked as ' || case when $2 then 'lost' else 'found' end); end if;
  update public.pets set data = data || case when $2 then jsonb_build_object('lost', coalesce(d->'lost', 'null'), 'lost_phone', $3, 'lost_info', $4)
    || case when d->>'lost' is null then jsonb_build_object('lost', floor(extract(epoch from now()))) else '{}' end else '{"lost":null,"lost_phone":"","lost_info":""}' end where uid = $1;
  if not $2 then delete from public.sightings s where s.pet = $1; end if; end $$;
create function public.save_health(pet uuid, entry jsonb) returns void language plpgsql security definer set search_path = '' as $$
declare t uuid := private.pet_team($1); e jsonb := $2; begin
  if e->>'kind' = 'weight' then
    if private.num(e, 'value', .2, 150) is null then raise exception 'Weight must be between 0.2 and 150 kg.'; end if;
    update public.health h set data = data || '{"due":null,"repeat_days":null}' where h.pet = $1 and not deleted and data->>'kind' = 'weight' and data->>'due' is not null; end if;
  if private.dt(e, 'due') is null and private.num(e, 'repeat_days', 1, 1500) is not null then
    e := e || jsonb_build_object('due', (private.dt(e, 'day')::date + private.num(e, 'repeat_days', 1, 1500)::int)::text); end if;
  insert into public.health(team, pet, data) values(t, $1, e); perform private.weigh($1); end $$;
create function public.done_health(entry uuid, today date) returns void language plpgsql security definer set search_path = '' as $$
declare h public.health; begin
  select * into h from public.health where uid = $1 and not deleted for update; perform private.member(h.team);
  if h.data->>'due' is null then raise exception 'That reminder is already done.'; end if;
  update public.health set data = data || '{"due":null,"repeat_days":null}' where uid = $1;
  insert into public.health(team, pet, data) values(h.team, h.pet, h.data || jsonb_build_object('day', $2, 'due', ($2 + (h.data->>'repeat_days')::int)::text)); end $$;
create function public.delete_health(entry uuid) returns void language plpgsql security definer set search_path = '' as $$
declare h public.health; begin select * into h from public.health where uid = $1 and not deleted; if h.uid is null then return; end if;
  perform private.member(h.team); update public.health set deleted = true where uid = $1; perform private.weigh(h.pet); end $$;
create function public.send_command(laptop uuid, tracker text, name text) returns void language plpgsql security definer set search_path = '' as $$
declare t uuid; begin select k.team into t from public.trackers k where k.laptop = $1 and k.id = $2; perform private.member(t);
  if (select count(*) from public.commands c where c.laptop = $1 and c.created > now() - interval '1 minute') >= 10 then raise exception 'Please wait a minute.'; end if;
  insert into public.commands(team, laptop, tracker, name) values(t, $1, $2, $3); end $$;

-- walks recorded on a phone
create function public.start_walk(team uuid, dogs uuid[]) returns uuid language plpgsql security definer set search_path = '' as $$
declare w uuid; d jsonb; begin perform private.member($1);
  if exists(select 1 from public.walks k where k.team = $1 and k.user_id = auth.uid() and k.ended is null) then raise exception 'Finish your current walk first.'; end if;
  select jsonb_object_agg(uid, jsonb_build_object('name', data->>'name')) into d from public.pets p where p.team = $1 and not p.deleted and uid = any($2);
  if d is null then raise exception 'Choose at least one dog.'; end if;
  insert into public.walks(team, user_id, walker, dogs) values($1, auth.uid(), (select m.name from public.members m where m.team = $1 and m.user_id = auth.uid()), d) returning id into w; return w; end $$;
create function public.save_walk(walk uuid, points jsonb, km real, dogs jsonb, finish boolean) returns void language plpgsql security definer set search_path = '' as $$
declare w public.walks; k text; begin select * into w from public.walks where id = $1 for update; perform private.member(w.team);
  if w.user_id is distinct from auth.uid() or w.ended is not null then raise exception 'This walk is finished or belongs to someone else.'; end if;
  if jsonb_typeof($2) <> 'array' or length($2::text) > 400000 then raise exception 'This walk is too long.'; end if;
  for k in select jsonb_object_keys(w.dogs) loop w.dogs := jsonb_set(w.dogs, array[k], jsonb_build_object('name', w.dogs->k->'name', 'pee', coalesce(($4->k->>'pee')::boolean, false),
    'poo', coalesce(($4->k->>'poo')::boolean, false), 'water', coalesce(($4->k->>'water')::boolean, false), 'fed', coalesce(($4->k->>'fed')::boolean, false), 'note', private.txt($4->k, 'note', 300))); end loop;
  update public.walks x set points = $2, km = greatest(0, least($3, 200)), dogs = w.dogs, ended = case when $5 then now() end where id = $1; end $$;
create function public.delete_walk(walk uuid) returns void language plpgsql security definer set search_path = '' as $$
declare w public.walks; begin select * into w from public.walks where id = $1; perform private.member(w.team, w.user_id is distinct from auth.uid()); delete from public.walks where id = $1; end $$;

-- one call for the whole screen; runs with the reader's own rights, so row level security applies
create function public.my_state(t uuid) returns jsonb language sql stable set search_path = '' as $$
  select jsonb_build_object('team', (select to_jsonb(x) from public.teams x where id = t),
    'members', (select coalesce(jsonb_agg(to_jsonb(m) order by joined), '[]') from public.members m where team = t),
    'pets', (select coalesce(jsonb_agg(p.data || jsonb_build_object('uid', p.uid, 'lost_code', p.lost_code, 'photo', p.photo_rev,
        'fix', (select jsonb_build_object('ts', ts, 'lat', lat, 'lon', lon, 'source', source, 'accuracy', accuracy, 'place', place) from public.fixes f where f.pet = p.uid order by ts desc limit 1),
        'steps', (select jsonb_build_object('day', day, 'n', steps) from public.steps s where s.pet = p.uid order by day desc limit 1),
        'sightings', (select count(*) from public.sightings s where s.pet = p.uid)) order by lower(p.data->>'name')), '[]') from public.pets p where team = t and not deleted),
    'due', (select coalesce(jsonb_agg(h.data || jsonb_build_object('uid', h.uid, 'pet', h.pet) order by h.data->>'due'), '[]') from public.health h where team = t and not deleted and data->>'due' is not null),
    'trackers', (select coalesce(jsonb_agg(k.data || jsonb_build_object('id', id, 'laptop', laptop, 'pet', pet)), '[]') from public.trackers k where team = t),
    'laptops', (select coalesce(jsonb_agg(info || jsonb_build_object('id', id, 'name', name, 'last_seen', extract(epoch from last_seen))), '[]') from public.laptops where team = t),
    'alerts', (select coalesce(jsonb_agg(a), '[]') from (select ts, level, text, pet from public.alerts where team = t order by ts desc limit 40) a),
    'walks', (select coalesce(jsonb_agg(w), '[]') from (select id, user_id, walker, started, ended, km, dogs, case when ended is null then points end points from public.walks where team = t order by started desc limit 40) w)) $$;
create function public.pet_detail(p uuid, hours int) returns jsonb language sql stable set search_path = '' as $$
  select jsonb_build_object('track', (select coalesce(jsonb_agg(f order by f.ts), '[]') from (select ts, lat, lon, source, place from public.fixes where pet = p and ts > extract(epoch from now()) - least(hours, 720) * 3600 order by ts desc limit 3000) f),
    'steps', (select coalesce(jsonb_agg(s order by s.day), '[]') from (select day, steps from public.steps where pet = p and day > current_date - 15) s),
    'health', (select coalesce(jsonb_agg(data || jsonb_build_object('uid', uid) order by data->>'day' desc, rev desc), '[]') from public.health where pet = p and not deleted),
    'sightings', (select coalesce(jsonb_agg(to_jsonb(s) - 'team' order by ts desc), '[]') from public.sightings s where pet = p)) $$;

-- public pages: only what the owner chose to show. Never the dog's position, chip number or customer details.
create function public.lost_page(code text) returns jsonb language sql stable security definer set search_path = '' as $$
  select jsonb_build_object('name', p.data->'name', 'breed', p.data->'breed', 'sex', p.data->'sex', 'since', p.data->'lost', 'phone', p.data->'lost_phone', 'info', p.data->'lost_info',
    'photo', (select jpg from public.photos where pet = p.uid)) from public.pets p where p.lost_code = $1 and not p.deleted $$;
create function public.report_sighting(code text, text text, contact text, lat double precision, lon double precision) returns void language plpgsql security definer set search_path = '' as $$
declare p public.pets; begin select * into p from public.pets x where x.lost_code = $1 and not x.deleted for update;
  if p.uid is null then raise exception 'This dog is no longer marked as lost. Thank you for looking.'; end if;
  if length(btrim(coalesce($2, ''))) < 3 then raise exception 'Please write what you saw.'; end if;
  if (select count(*) from public.sightings s where s.pet = p.uid and s.ts > now() - interval '1 hour') >= 20 then raise exception 'Many people have just reported. Please phone the owner.'; end if;
  insert into public.sightings(team, pet, text, contact, lat, lon) values(p.team, p.uid, left(btrim($2), 500), left(btrim(coalesce($3, '')), 80),
    case when $4 between -90 and 90 and $5 between -180 and 180 then $4 end, case when $4 between -90 and 90 and $5 between -180 and 180 then $5 end);
  insert into public.alerts(team, pet, ts, level, kind, text) values(p.team, p.uid, extract(epoch from clock_timestamp()), 'critical', 'sighting', 'Someone may have seen ' || (p.data->>'name')); end $$;
create function public.adopt_page(code text) returns jsonb language sql stable security definer set search_path = '' as $$
  select jsonb_build_object('name', t.name, 'phone', t.phone, 'dogs', (select coalesce(jsonb_agg(jsonb_build_object('id', p.uid, 'name', p.data->'name', 'breed', p.data->'breed', 'sex', p.data->'sex', 'born', p.data->'born',
    'story', p.data->'story', 'photo', p.photo_rev is not null) order by p.data->>'intake'), '[]') from public.pets p where p.team = t.id and not p.deleted and p.data->>'kind' = 'shelter' and p.data->>'adoption' = 'available'))
  from public.teams t where t.code = $1 and t.public_on $$;
create function public.adopt_photo(code text, pet uuid) returns text language sql stable security definer set search_path = '' as $$
  select f.jpg from public.photos f join public.pets p on p.uid = f.pet join public.teams t on t.id = p.team
  where t.code = $1 and t.public_on and p.uid = $2 and not p.deleted and p.data->>'kind' = 'shelter' and p.data->>'adoption' = 'available' $$;

-- the laptop: sends its changes, gets everything that changed since its last visit
create function public.laptop_sync(token text, body jsonb) returns jsonb language plpgsql security definer set search_path = '' as $$
declare l public.laptops; r jsonb; t uuid; res jsonb; since bigint := coalesce((body->>'since')::bigint, 0); begin
  select * into l from public.laptops where hash = private.hash($1);
  if l.id is null then return '{"error":"unknown"}'; end if;
  t := l.team; perform pg_advisory_xact_lock(hashtextextended(t::text, 0));
  update public.laptops set last_seen = now(), info = case when $2 ? 'info' and length(($2->'info')::text) < 200000 then $2->'info' else info end where id = l.id;
  for r in select * from jsonb_array_elements(coalesce($2->'pets', '[]')) loop
    if exists(select 1 from public.pets where uid = (r->>'uid')::uuid) then update public.pets set data = data || (r->'set') where uid = (r->>'uid')::uuid and team = t and not deleted;
    elsif (select count(*) from public.pets where team = t and not deleted) < 1000 then insert into public.pets(uid, team, data) values((r->>'uid')::uuid, t, r->'set'); end if; end loop;
  for r in select * from jsonb_array_elements(coalesce($2->'health', '[]')) loop
    if exists(select 1 from public.health where uid = (r->>'uid')::uuid) then update public.health set data = data || (r->'set') where uid = (r->>'uid')::uuid and team = t and not deleted;
    else insert into public.health(uid, team, pet, data) select (r->>'uid')::uuid, t, uid, r->'set' from public.pets where uid = (r->>'pet')::uuid and team = t and not deleted; end if; end loop;
  for r in select * from jsonb_array_elements(coalesce($2->'photos', '[]')) loop
    if r->>'jpg' ~ '^/9j/[A-Za-z0-9+/]+=*$' and length(r->>'jpg') <= 900000 then
      insert into public.photos select uid, t, r->>'jpg' from public.pets where uid = (r->>'pet')::uuid and team = t and not deleted on conflict(pet) do update set jpg = excluded.jpg;
      update public.pets set photo_rev = nextval('private.revs') where uid = (r->>'pet')::uuid and team = t and not deleted; end if; end loop;
  perform private.drop_pet(uid) from public.pets where team = t and uid in (select x::uuid from jsonb_array_elements_text(coalesce($2->'gone_pets', '[]')) x);
  update public.health set deleted = true where team = t and not deleted and uid in (select x::uuid from jsonb_array_elements_text(coalesce($2->'gone_health', '[]')) x);
  if $2 ? 'trackers' then
    delete from public.trackers where laptop = l.id and id not in (select x->>'id' from jsonb_array_elements($2->'trackers') x);
    insert into public.trackers(laptop, id, team, pet, data) select l.id, x->>'id', t, (select uid from public.pets where uid = (x->>'pet')::uuid and team = t and not deleted), x->'data'
      from jsonb_array_elements($2->'trackers') x on conflict(laptop, id) do update set pet = excluded.pet, data = excluded.data; end if;
  insert into public.fixes(team, pet, ts, lat, lon, source, accuracy, place) select t, p.uid, (x->>1)::float8, (x->>2)::float8, (x->>3)::float8, left(x->>4, 20), (x->>5)::float8, left(x->>6, 80)
    from jsonb_array_elements(coalesce($2->'fixes', '[]')) x join public.pets p on p.uid = (x->>0)::uuid and p.team = t and not p.deleted
    where (x->>2)::float8 between -90 and 90 and (x->>3)::float8 between -180 and 180 on conflict do nothing;
  insert into public.steps(team, pet, day, steps) select t, p.uid, (x->>1)::date, (x->>2)::int from jsonb_array_elements(coalesce($2->'steps', '[]')) x
    join public.pets p on p.uid = (x->>0)::uuid and p.team = t and not p.deleted on conflict(pet, day) do update set steps = excluded.steps;
  insert into public.alerts(team, pet, ts, level, kind, text) select t, p.uid, (x->>0)::float8, x->>1, left(x->>2, 60), left(x->>4, 500) from jsonb_array_elements(coalesce($2->'alerts', '[]')) x
    left join public.pets p on p.uid = (x->>3)::uuid and p.team = t and not p.deleted on conflict do nothing;
  update public.commands c set state = x->>1 from jsonb_array_elements(coalesce($2->'done', '[]')) x where c.id = (x->>0)::bigint and c.laptop = l.id and x->>1 in ('sent', 'failed');
  update public.commands set state = 'expired' where laptop = l.id and state = 'waiting' and created < now() - interval '10 minutes';
  if since = 0 or random() < .001 then
    delete from public.fixes where team = t and ts < extract(epoch from now()) - 90 * 86400; delete from public.alerts where team = t and ts < extract(epoch from now()) - 90 * 86400;
    delete from public.commands where team = t and created < now() - interval '7 days'; end if;
  with p as (select uid, data, photo_rev, deleted, rev from public.pets where team = t and rev > since), h as (select uid, pet, data, deleted, rev from public.health where team = t and rev > since),
       m as (select rev from p union all select rev from h)
  select jsonb_build_object('rev', greatest(since, (select max(rev) from m)), 'team', (select name from public.teams where id = t),
    'pets', (select coalesce(jsonb_agg(to_jsonb(p) order by rev), '[]') from p), 'health', (select coalesce(jsonb_agg(to_jsonb(h) order by rev), '[]') from h),
    'commands', (select coalesce(jsonb_agg(jsonb_build_object('id', id, 'tracker', tracker, 'name', name) order by id), '[]') from public.commands where laptop = l.id and state = 'waiting')) into res;
  return res;
end $$;
create function public.laptop_photo(token text, pet uuid) returns text language sql stable security definer set search_path = '' as $$
  select f.jpg from public.photos f join public.laptops l on l.team = f.team where l.hash = private.hash($1) and f.pet = $2 $$;

-- who may call what
do $$ declare f record; begin
  for f in select p.oid::regprocedure sig, p.proname n, s.nspname s from pg_proc p join pg_namespace s on s.oid = p.pronamespace where s.nspname in ('public', 'private') loop
    if f.n = 'my_teams' then continue; end if;
    execute format('revoke all on function %s from public, anon, authenticated', f.sig);
    if f.s = 'public' then
      execute format('grant execute on function %s to %s', f.sig, case when f.n in ('lost_page', 'report_sighting', 'adopt_page', 'adopt_photo') then 'anon, authenticated' when f.n in ('laptop_sync', 'laptop_photo') then 'anon' else 'authenticated' end);
    end if;
  end loop;
end $$;
