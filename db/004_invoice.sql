begin;

create table invoice_draft(
  id uuid primary key default gen_random_uuid(),
  work_order_id uuid not null unique,
  site_id uuid not null,
  revision_id uuid not null,
  snapshot_id uuid not null references handover_snapshot(id),
  total_pence bigint not null check (total_pence >= 0),
  created_by text not null,
  created_at timestamptz not null default now(),
  foreign key (work_order_id, site_id) references work_order(id, site_id),
  foreign key (site_id, revision_id) references quote_revision(site_id, id));

create trigger invoice_draft_immutable before update or delete on invoice_draft
  for each row execute function forbid_change();

revoke all on invoice_draft from public;

create function make_invoice_draft(p_work_order_id uuid) returns uuid
language plpgsql security invoker set search_path = pg_catalog, public as $$
declare
  v_site uuid; v_wo public.work_order%rowtype; v_id uuid;
  v_snap public.handover_snapshot%rowtype; v_total bigint;
begin
  -- staff check before taking any lock
  select site_id into v_site from public.work_order where id = p_work_order_id;
  if v_site is null or not exists (
    select 1 from public.site_member
    where site_id = v_site and principal = public.app_principal() and role = 'staff'
  ) then
    raise exception 'not permitted' using errcode = '42501';
  end if;

  -- serialise with publication and concurrent invoice creation
  select * into v_wo from public.work_order where id = p_work_order_id for update;

  -- idempotent replay
  select id into v_id from public.invoice_draft where work_order_id = v_wo.id;
  if found then return v_id; end if;

  -- latest published snapshot must be complete
  select * into v_snap from public.handover_snapshot
  where work_order_id = v_wo.id order by version desc limit 1;
  if not found then
    raise exception 'handover not published' using errcode = 'P0001';
  end if;
  if jsonb_typeof(v_snap.areas) <> 'array' or jsonb_array_length(v_snap.areas) = 0 or exists (
    select 1 from jsonb_array_elements(v_snap.areas) a
    where jsonb_typeof(a) <> 'object'
       or jsonb_typeof(a->'name') is distinct from 'string'
       or a->'complete' is distinct from 'true'::jsonb
  ) then
    raise exception 'latest published handover is not complete' using errcode = 'P0001';
  end if;

  -- accepted price, fixed by the accepted revision
  select q.total_pence into v_total
  from public.quote_revision q
  join public.acceptance ac on ac.id = v_wo.acceptance_id and ac.outcome = 'accepted' and ac.revision_id = q.id and ac.site_id = q.site_id
  where q.id = v_wo.revision_id and q.site_id = v_wo.site_id;
  if v_total is null then
    raise exception 'accepted price not found' using errcode = 'P0001';
  end if;

  insert into public.invoice_draft(work_order_id, site_id, revision_id, snapshot_id, total_pence, created_by)
  values (v_wo.id, v_wo.site_id, v_wo.revision_id, v_snap.id, v_total, public.app_principal())
  returning id into v_id;
  return v_id;
end $$;

revoke all on function make_invoice_draft(uuid) from public;
-- grant execute on function make_invoice_draft(uuid) to <your app role>;

commit;
