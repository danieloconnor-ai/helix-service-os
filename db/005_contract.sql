begin;
create table service_contract (
  id uuid primary key,
  name text not null,
  extra_sqm integer check (extra_sqm between 1 and 2000)
);
create table contract_site (
  contract_id uuid not null references service_contract,
  site_id uuid primary key references site
);
create table contract_invoice (
  id uuid primary key default gen_random_uuid(),
  contract_id uuid not null unique references service_contract,
  total_pence bigint not null check (total_pence >= 0),
  lines jsonb not null check (jsonb_array_length(lines) = 3),
  created_at timestamptz not null default now(),
  created_by text not null
);
create trigger contract_invoice_immutable before update or delete on contract_invoice
  for each row execute function forbid_change();

create function draft_contract_invoice(p_contract uuid) returns uuid
language plpgsql set search_path = pg_catalog, public as $$
declare
  actor text := app_principal();
  result uuid;
  items jsonb;
  total bigint;
begin
  perform 1 from service_contract where id=p_contract for update;
  if not found or (select count(*) from contract_site where contract_id=p_contract) <> 3
    or exists (select 1 from contract_site cs where cs.contract_id=p_contract and not exists
      (select 1 from site_member m where m.site_id=cs.site_id and m.principal=actor and m.role='staff')) then
    raise exception 'Contract unavailable' using errcode='42501';
  end if;
  select id into result from contract_invoice where contract_id=p_contract;
  if found then return result; end if;
  perform s.id from site s join contract_site cs on cs.site_id=s.id
    where cs.contract_id=p_contract order by s.id for update of s;
  perform w.id from work_order w join site s on s.current_revision_id=w.revision_id
    join contract_site cs on cs.site_id=s.id where cs.contract_id=p_contract
    order by w.id for update of w;
  select jsonb_agg(jsonb_build_object('site_id',s.id,'name',s.name,'revision_id',q.id,
      'work_order_id',w.id,'snapshot_id',h.id,'total_pence',q.total_pence) order by s.name), sum(q.total_pence)
    into items,total
    from contract_site cs join site s on cs.site_id=s.id
    join quote_revision q on q.id=s.current_revision_id and q.site_id=s.id
    join work_order w on w.revision_id=q.id and w.site_id=s.id
    join acceptance a on a.id=w.acceptance_id and a.revision_id=q.id and a.outcome='accepted'
    join lateral (select id,areas from handover_snapshot where work_order_id=w.id order by version desc limit 1) h on true
    where cs.contract_id=p_contract and handover_areas_ok(h.areas) and not exists
      (select 1 from jsonb_array_elements(h.areas) e where e->'complete' is distinct from 'true'::jsonb);
  if coalesce(jsonb_array_length(items),0) <> 3 then
    raise exception 'Three completed site handovers required';
  end if;
  insert into contract_invoice(contract_id,total_pence,lines,created_by)
    values(p_contract,total,items,actor) returning id into result;
  return result;
end $$;
revoke all on function draft_contract_invoice(uuid) from public;
commit;
