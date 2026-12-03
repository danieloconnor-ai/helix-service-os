begin;
alter table work_order add constraint work_order_id_site_uq unique (id, site_id);
create table handover_draft(
 work_order_id uuid primary key,
 site_id uuid not null,
 version int not null check (version > 0),
 areas jsonb not null,
 client_note text not null check (length(client_note) <= 1000),
 updated_by text not null,
 updated_at timestamptz not null default now(),
 foreign key (work_order_id, site_id) references work_order(id, site_id));
create table handover_snapshot(
 id uuid primary key default gen_random_uuid(),
 work_order_id uuid not null,
 site_id uuid not null,
 version int not null check (version > 0),
 areas jsonb not null,
 client_note text not null,
 published_by text not null,
 published_at timestamptz not null default now(),
 unique (work_order_id, version),
 foreign key (work_order_id, site_id) references work_order(id, site_id));
create trigger handover_snapshot_immutable before update or delete on handover_snapshot
 for each row execute function forbid_change();
create function handover_areas_ok(a jsonb) returns boolean language sql immutable
set search_path = pg_catalog, public as $$
 select case when a is null or jsonb_typeof(a) <> 'array' then false
 else jsonb_array_length(a) between 1 and 50 and not exists (
 select 1 from jsonb_array_elements(a) e
 where jsonb_typeof(e) <> 'object'
 or jsonb_typeof(e->'name') is distinct from 'string'
 or length(e->>'name') not between 1 and 100
 or jsonb_typeof(e->'complete') is distinct from 'boolean') end $$;
-- Trusted boundary: app_principal() comes from the backend-authenticated session.
create function handover_save(p_order uuid, p_expected int, p_areas jsonb, p_note text)
returns int language plpgsql set search_path = pg_catalog, public as $$
declare v_p text; v_s uuid; v_v int; v_a jsonb;
begin
 if p_order is null or p_expected is null or p_expected < 0 or p_note is null
 or length(p_note) > 1000 or not coalesce(handover_areas_ok(p_areas), false) then
 raise exception 'invalid argument' using errcode = '22023'; end if;
 v_p := app_principal();
 select site_id into v_s from work_order where id = p_order;
 if v_s is null or not exists (select 1 from site_member where site_id = v_s
 and principal = v_p and role = 'staff') then
 raise exception 'forbidden' using errcode = '42501'; end if;
 perform 1 from work_order where id = p_order for update;
 select jsonb_agg(jsonb_build_object('name', e->>'name', 'complete', (e->>'complete')::boolean))
 into v_a from jsonb_array_elements(p_areas) e;
 select version into v_v from handover_draft where work_order_id = p_order;
 if v_v is null then
 if p_expected <> 0 then raise exception 'stale draft' using errcode = 'P0412'; end if;
 insert into handover_draft(work_order_id, site_id, version, areas, client_note, updated_by)
 values (p_order, v_s, 1, v_a, p_note, v_p);
 return 1;
 end if;
 if v_v <> p_expected then raise exception 'stale draft' using errcode = 'P0412'; end if;
 update handover_draft set version = v_v + 1, areas = v_a, client_note = p_note,
 updated_by = v_p, updated_at = now() where work_order_id = p_order;
 return v_v + 1;
end $$;
create function handover_publish(p_order uuid, p_version int)
returns table(r_snapshot uuid, r_version int, r_replay boolean)
language plpgsql set search_path = pg_catalog, public as $$
declare v_p text; v_s uuid; v_id uuid; v_d handover_draft;
begin
 if p_order is null or p_version is null or p_version < 1 then
 raise exception 'invalid argument' using errcode = '22023'; end if;
 v_p := app_principal();
 select site_id into v_s from work_order where id = p_order;
 if v_s is null or not exists (select 1 from site_member where site_id = v_s
 and principal = v_p and role = 'staff') then
 raise exception 'forbidden' using errcode = '42501'; end if;
 perform 1 from work_order where id = p_order for update;
 select id into v_id from handover_snapshot where work_order_id = p_order and version = p_version;
 if found then return query select v_id, p_version, true; return; end if;
 select * into v_d from handover_draft where work_order_id = p_order;
 if not found or v_d.version <> p_version then
 raise exception 'stale draft' using errcode = 'P0412'; end if;
 insert into handover_snapshot(work_order_id, site_id, version, areas, client_note, published_by)
 values (p_order, v_s, v_d.version, v_d.areas, v_d.client_note, v_p) returning id into v_id;
 return query select v_id, p_version, false;
end $$;
create function handover_read(p_order uuid)
returns table(r_version int, r_areas jsonb, r_note text, r_published_at timestamptz)
language plpgsql stable set search_path = pg_catalog, public as $$
declare v_p text; v_s uuid;
begin
 if p_order is null then raise exception 'invalid argument' using errcode = '22023'; end if;
 v_p := app_principal();
 select site_id into v_s from work_order where id = p_order;
 if v_s is null or not exists (select 1 from site_member where site_id = v_s
 and principal = v_p and role = 'customer') then
 raise exception 'forbidden' using errcode = '42501'; end if;
 return query select s.version, s.areas, s.client_note, s.published_at
 from handover_snapshot s where s.work_order_id = p_order order by s.version desc limit 1;
end $$;
revoke all on function handover_areas_ok(jsonb), handover_save(uuid, int, jsonb, text),
 handover_publish(uuid, int), handover_read(uuid) from public;
commit;
