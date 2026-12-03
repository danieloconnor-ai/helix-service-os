begin;
create table site(
 id uuid primary key default gen_random_uuid(),
 name text not null check (length(name) > 0),
 current_revision_id uuid,
 created_at timestamptz not null default now());
create table site_member(
 site_id uuid not null references site(id),
 principal text not null check (length(principal) > 0),
 role text not null check (role in ('customer','staff')),
 primary key (site_id, principal));
create table quote_revision(
 id uuid primary key default gen_random_uuid(),
 site_id uuid not null references site(id),
 revision int not null check (revision > 0),
 total_pence bigint not null check (total_pence >= 0),
 created_at timestamptz not null default now(),
 unique (site_id, revision),
 unique (site_id, id));
alter table site add constraint site_current_revision_fk
 foreign key (id, current_revision_id) references quote_revision(site_id, id);
create table acceptance(
 id uuid primary key default gen_random_uuid(),
 site_id uuid not null,
 revision_id uuid not null,
 principal text not null,
 idempotency_key text not null check (length(idempotency_key) between 8 and 128),
 request_hash text not null,
 outcome text not null check (outcome in ('accepted','held_stale','held_altered','already_accepted')),
 created_at timestamptz not null default now(),
 foreign key (site_id, revision_id) references quote_revision(site_id, id),
 foreign key (site_id, principal) references site_member(site_id, principal),
 unique (site_id, principal, idempotency_key));
create unique index acceptance_one_accepted on acceptance(revision_id) where outcome = 'accepted';
create table work_order(
 id uuid primary key default gen_random_uuid(),
 site_id uuid not null,
 revision_id uuid not null unique,
 acceptance_id uuid not null unique references acceptance(id),
 created_at timestamptz not null default now(),
 foreign key (site_id, revision_id) references quote_revision(site_id, id));
create function forbid_change() returns trigger language plpgsql
set search_path = pg_catalog, public as $$
begin raise exception '% is immutable', tg_table_name using errcode = '55000'; end $$;
create trigger quote_revision_immutable before update or delete on quote_revision
 for each row execute function forbid_change();
create trigger acceptance_immutable before update or delete on acceptance
 for each row execute function forbid_change();
create trigger work_order_immutable before update or delete on work_order
 for each row execute function forbid_change();
-- Trusted boundary: backend runs set_config('app.principal', id, true) per transaction.
create function app_principal() returns text language plpgsql stable
set search_path = pg_catalog, public as $$
declare p text := nullif(current_setting('app.principal', true), '');
begin
 if p is null then raise exception 'no principal' using errcode = '28000'; end if;
 return p;
end $$;
create function create_revision(p_site uuid, p_total bigint) returns uuid
language plpgsql set search_path = pg_catalog, public as $$
declare v_id uuid; v_n int;
begin
 if not exists (select 1 from site_member where site_id = p_site
 and principal = app_principal() and role = 'staff') then
 raise exception 'forbidden' using errcode = '42501'; end if;
 perform 1 from site where id = p_site for update;
 select coalesce(max(revision), 0) + 1 into v_n from quote_revision where site_id = p_site;
 insert into quote_revision(site_id, revision, total_pence) values (p_site, v_n, p_total)
 returning id into v_id;
 update site set current_revision_id = v_id where id = p_site;
 return v_id;
end $$;
create function accept_quote(p_site uuid, p_revision uuid, p_total bigint, p_key text)
returns table(r_outcome text, r_work_order_id uuid, r_replay boolean)
language plpgsql set search_path = pg_catalog, public as $$
declare v_p text; v_h text; v_cur uuid; v_rev quote_revision;
 v_a acceptance; v_o text; v_acc uuid; v_w uuid;
begin
 if p_site is null or p_revision is null or p_total is null or p_key is null
 or p_total < 0 or length(p_key) not between 8 and 128 then
 raise exception 'invalid argument' using errcode = '22023'; end if;
 v_p := app_principal();
 if not exists (select 1 from site_member where site_id = p_site
 and principal = v_p and role = 'customer') then
 raise exception 'forbidden' using errcode = '42501'; end if;
 v_h := encode(sha256(convert_to(concat_ws('|', p_site, p_revision, p_total), 'UTF8')), 'hex');
 select current_revision_id into v_cur from site where id = p_site for update;
 select * into v_a from acceptance
 where site_id = p_site and principal = v_p and idempotency_key = p_key;
 if found then
 if v_a.request_hash <> v_h then
 raise exception 'idempotency key reused with different payload' using errcode = 'P0409';
 end if;
 return query select v_a.outcome,
 (select w.id from work_order w where w.revision_id = v_a.revision_id
 and v_a.outcome in ('accepted','already_accepted')), true;
 return;
 end if;
 select * into v_rev from quote_revision where id = p_revision and site_id = p_site;
 if not found then raise exception 'unknown revision' using errcode = 'P0404'; end if;
 if v_rev.id is distinct from v_cur then v_o := 'held_stale';
 elsif v_rev.total_pence is distinct from p_total then v_o := 'held_altered';
 elsif exists (select 1 from acceptance where revision_id = v_rev.id and outcome = 'accepted')
 then v_o := 'already_accepted';
 else v_o := 'accepted'; end if;
 insert into acceptance(site_id, revision_id, principal, idempotency_key, request_hash, outcome)
 values (p_site, v_rev.id, v_p, p_key, v_h, v_o) returning id into v_acc;
 if v_o = 'accepted' then
 insert into work_order(site_id, revision_id, acceptance_id)
 values (p_site, v_rev.id, v_acc) returning id into v_w;
 elsif v_o = 'already_accepted' then
 select w.id into v_w from work_order w where w.revision_id = v_rev.id;
 end if;
 return query select v_o, v_w, false;
end $$;
revoke all on function forbid_change(), app_principal(), create_revision(uuid, bigint),
 accept_quote(uuid, uuid, bigint, text) from public;
commit;
