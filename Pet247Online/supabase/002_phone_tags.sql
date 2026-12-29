-- Bluetooth tags paired with a phone: the phone lends its own internet and GPS, so the dog needs no SIM.
create table public.tags(pet uuid primary key references public.pets on delete cascade, team uuid not null references public.teams on delete cascade, name text not null default '',
  battery int, rings boolean, near boolean not null default true, phone text not null default '', seen timestamptz not null default now());
create index on public.tags(team);
alter table public.tags enable row level security;
revoke all on public.tags from anon, authenticated;
create policy own_team on public.tags for select to authenticated using (team in (select private.my_teams()));
grant select on public.tags to authenticated;

-- near: the phone is connected to the tag right now. The position is the phone's own.
create function public.phone_tag(pet uuid, near boolean, tag text, battery int, rings boolean, lat double precision, lon double precision, accuracy double precision) returns void
language plpgsql security definer set search_path = '' as $$
declare t uuid := private.pet_team($1); was boolean; who text; n double precision := extract(epoch from clock_timestamp()); begin
  select m.name into who from public.members m where m.team = t and m.user_id = auth.uid();
  select k.near into was from public.tags k where k.pet = $1 for update;
  insert into public.tags as k(pet, team, name, battery, rings, near, phone, seen)
    values($1, t, left(btrim(coalesce($3, '')), 60), case when $4 between 0 and 100 then $4 end, $5, coalesce($2, false), coalesce(who, ''), now())
    on conflict on constraint tags_pkey do update set name = excluded.name, battery = coalesce(excluded.battery, k.battery), rings = coalesce(excluded.rings, k.rings),
      near = excluded.near, phone = excluded.phone, seen = case when excluded.near then excluded.seen else k.seen end;
  if $6 between -90 and 90 and $7 between -180 and 180 and $8 between 0 and 200 and not exists(select 1 from public.fixes f where f.pet = $1 and f.source = 'phone' and f.ts > n - 10) then
    insert into public.fixes(team, pet, ts, lat, lon, source, accuracy) values(t, $1, n, $6, $7, 'phone', $8) on conflict do nothing; end if;
  if was and not coalesce($2, false) and not exists(select 1 from public.alerts a where a.pet = $1 and a.kind = 'tag-away' and a.ts > n - 60) then
    insert into public.alerts(team, pet, ts, level, kind, text) select t, $1, n, 'warning', 'tag-away', (p.data->>'name') || ' is out of reach of ' || coalesce(nullif(who, ''), 'the') || case when coalesce(who, '') = '' then ' phone' else '''s phone' end
      from public.pets p where p.uid = $1 on conflict do nothing; end if;
  if random() < .01 then delete from public.fixes f where f.team = t and f.ts < n - 90 * 86400; delete from public.alerts a where a.team = t and a.ts < n - 90 * 86400; end if;
end $$;
create function public.forget_tag(pet uuid) returns void language plpgsql security definer set search_path = '' as $$
begin perform private.pet_team($1); delete from public.tags k where k.pet = $1; end $$;
revoke all on function public.phone_tag(uuid, boolean, text, int, boolean, double precision, double precision, double precision), public.forget_tag(uuid) from public, anon, authenticated;
grant execute on function public.phone_tag(uuid, boolean, text, int, boolean, double precision, double precision, double precision), public.forget_tag(uuid) to authenticated;

create or replace function private.drop_pet(p uuid) returns void language plpgsql set search_path = '' as $$
begin
  delete from public.fixes where pet = p; delete from public.steps where pet = p; delete from public.photos where pet = p; delete from public.tags where pet = p;
  delete from public.alerts where pet = p; delete from public.sightings where pet = p; update public.trackers set pet = null where pet = p;
  update public.health set deleted = true where pet = p and not deleted;
  update public.pets set deleted = true, photo_rev = null where uid = p and not deleted;
end $$;
create or replace function public.my_state(t uuid) returns jsonb language sql stable set search_path = '' as $$
  select jsonb_build_object('team', (select to_jsonb(x) from public.teams x where id = t),
    'members', (select coalesce(jsonb_agg(to_jsonb(m) order by joined), '[]') from public.members m where team = t),
    'pets', (select coalesce(jsonb_agg(p.data || jsonb_build_object('uid', p.uid, 'lost_code', p.lost_code, 'photo', p.photo_rev,
        'fix', (select jsonb_build_object('ts', ts, 'lat', lat, 'lon', lon, 'source', source, 'accuracy', accuracy, 'place', place) from public.fixes f where f.pet = p.uid order by ts desc limit 1),
        'steps', (select jsonb_build_object('day', day, 'n', steps) from public.steps s where s.pet = p.uid order by day desc limit 1),
        'sightings', (select count(*) from public.sightings s where s.pet = p.uid)) order by lower(p.data->>'name')), '[]') from public.pets p where team = t and not deleted),
    'due', (select coalesce(jsonb_agg(h.data || jsonb_build_object('uid', h.uid, 'pet', h.pet) order by h.data->>'due'), '[]') from public.health h where team = t and not deleted and data->>'due' is not null),
    'trackers', (select coalesce(jsonb_agg(k.data || jsonb_build_object('id', id, 'laptop', laptop, 'pet', pet)), '[]') from public.trackers k where team = t),
    'laptops', (select coalesce(jsonb_agg(info || jsonb_build_object('id', id, 'name', name, 'last_seen', extract(epoch from last_seen))), '[]') from public.laptops where team = t),
    'tags', (select coalesce(jsonb_agg(jsonb_build_object('pet', pet, 'name', name, 'battery', battery, 'rings', rings, 'near', near, 'phone', phone, 'seen', extract(epoch from seen))), '[]') from public.tags where team = t),
    'alerts', (select coalesce(jsonb_agg(a), '[]') from (select ts, level, text, pet from public.alerts where team = t order by ts desc limit 40) a),
    'walks', (select coalesce(jsonb_agg(w), '[]') from (select id, user_id, walker, started, ended, km, dogs, case when ended is null then points end points from public.walks where team = t order by started desc limit 40) w)) $$;

-- two alerts in the same millisecond must never cancel the report itself
create or replace function public.report_sighting(code text, text text, contact text, lat double precision, lon double precision) returns void language plpgsql security definer set search_path = '' as $$
declare p public.pets; begin select * into p from public.pets x where x.lost_code = $1 and not x.deleted for update;
  if p.uid is null then raise exception 'This dog is no longer marked as lost. Thank you for looking.'; end if;
  if length(btrim(coalesce($2, ''))) < 3 then raise exception 'Please write what you saw.'; end if;
  if (select count(*) from public.sightings s where s.pet = p.uid and s.ts > now() - interval '1 hour') >= 20 then raise exception 'Many people have just reported. Please phone the owner.'; end if;
  insert into public.sightings(team, pet, text, contact, lat, lon) values(p.team, p.uid, left(btrim($2), 500), left(btrim(coalesce($3, '')), 80),
    case when $4 between -90 and 90 and $5 between -180 and 180 then $4 end, case when $4 between -90 and 90 and $5 between -180 and 180 then $5 end);
  insert into public.alerts(team, pet, ts, level, kind, text) values(p.team, p.uid, extract(epoch from clock_timestamp()), 'critical', 'sighting', 'Someone may have seen ' || (p.data->>'name')) on conflict do nothing; end $$;
create or replace function public.set_lost(pet uuid, on_ boolean, phone text, info text) returns void language plpgsql security definer set search_path = '' as $$
declare t uuid := private.pet_team($1); d jsonb; n text; begin
  select data into d from public.pets where uid = $1 for update; n := d->>'name';
  if $2 <> (d->>'lost' is not null) then insert into public.alerts(team, pet, ts, level, kind, text)
    values(t, $1, extract(epoch from clock_timestamp()), case when $2 then 'critical' else 'info' end, 'lost-online', n || ' is marked as ' || case when $2 then 'lost' else 'found' end) on conflict do nothing; end if;
  update public.pets set data = data || case when $2 then jsonb_build_object('lost', coalesce(d->'lost', 'null'), 'lost_phone', $3, 'lost_info', $4)
    || case when d->>'lost' is null then jsonb_build_object('lost', floor(extract(epoch from now()))) else '{}' end else '{"lost":null,"lost_phone":"","lost_info":""}' end where uid = $1;
  if not $2 then delete from public.sightings s where s.pet = $1; end if; end $$;
