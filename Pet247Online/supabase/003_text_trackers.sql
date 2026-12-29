-- Trackers followed by text message: the owner's phone asks, the owner pastes the answer. No server and no laptop.
-- The tracker's text password is never sent here; it stays on the owner's phone.
create table public.text_trackers(pet uuid primary key references public.pets on delete cascade, team uuid not null references public.teams on delete cascade,
  sim text not null, battery int check (battery between 0 and 100), seen timestamptz);
create index on public.text_trackers(team);
alter table public.text_trackers enable row level security;
revoke all on public.text_trackers from anon, authenticated;
create policy own_team on public.text_trackers for select to authenticated using (team in (select private.my_teams()));
grant select on public.text_trackers to authenticated;

create function public.save_text_tracker(pet uuid, sim text) returns void language plpgsql security definer set search_path = '' as $$
declare t uuid := private.pet_team($1); n text := regexp_replace(coalesce($2, ''), '[ ()-]', '', 'g'); begin
  if n = '' then delete from public.text_trackers k where k.pet = $1; return; end if;
  if n !~ '^\+?[0-9]{5,16}$' then raise exception 'That is not a phone number. Use only digits, with + and the country code if you like.'; end if;
  insert into public.text_trackers as k(pet, team, sim) values($1, t, n) on conflict on constraint text_trackers_pkey do update
    set sim = excluded.sim, battery = case when k.sim = excluded.sim then k.battery end, seen = case when k.sim = excluded.sim then k.seen end; end $$;

-- rough: the tracker said it used phone masts, not satellites
create function public.text_fix(pet uuid, ts double precision, lat double precision, lon double precision, rough boolean, battery int) returns void language plpgsql security definer set search_path = '' as $$
declare t uuid := private.pet_team($1); n double precision := extract(epoch from clock_timestamp()); begin
  if $2 is null or $2 not between n - 7 * 86400 and n + 120 then raise exception 'Choose a time within the last 7 days.'; end if;
  if ($3 is null) <> ($4 is null) or $3 not between -90 and 90 or $4 not between -180 and 180 or ($3 = 0 and $4 = 0) then raise exception 'That position is not valid.'; end if;
  if $3 is not null then insert into public.fixes(team, pet, ts, lat, lon, source) values(t, $1, least($2, n), $3, $4, case when $5 then 'text-rough' else 'text' end) on conflict do nothing; end if;
  update public.text_trackers k set seen = greatest(k.seen, to_timestamp(least($2, n))), battery = case when $6 between 0 and 100 and (k.seen is null or to_timestamp($2) >= k.seen) then $6 else k.battery end where k.pet = $1; end $$;
revoke all on function public.save_text_tracker(uuid, text), public.text_fix(uuid, double precision, double precision, double precision, boolean, int) from public, anon, authenticated;
grant execute on function public.save_text_tracker(uuid, text), public.text_fix(uuid, double precision, double precision, double precision, boolean, int) to authenticated;

create or replace function private.drop_pet(p uuid) returns void language plpgsql set search_path = '' as $$
begin
  delete from public.fixes where pet = p; delete from public.steps where pet = p; delete from public.photos where pet = p; delete from public.tags where pet = p; delete from public.text_trackers where pet = p;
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
    'texts', (select coalesce(jsonb_agg(jsonb_build_object('pet', pet, 'sim', sim, 'battery', battery, 'seen', extract(epoch from seen))), '[]') from public.text_trackers where team = t),
    'alerts', (select coalesce(jsonb_agg(a), '[]') from (select ts, level, text, pet from public.alerts where team = t order by ts desc limit 40) a),
    'walks', (select coalesce(jsonb_agg(w), '[]') from (select id, user_id, walker, started, ended, km, dogs, case when ended is null then points end points from public.walks where team = t order by started desc limit 40) w)) $$;
