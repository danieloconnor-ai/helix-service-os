-- Run after contract.sql in a fresh fictional database. Reverts the exercise.
begin;
do $$
declare
  job record;
  order_id uuid;
  contract_id uuid := (select id from service_contract);
  first_id uuid;
  replay_id uuid;
  refused boolean := false;
begin
  perform set_config('app.principal','demo-supervisor',true);
  begin
    perform draft_contract_invoice(contract_id);
  exception when raise_exception then
    if sqlerrm <> 'Three completed site handovers required' then raise; end if;
    refused := true;
  end;
  if not refused then raise exception 'An unsigned contract reached invoicing'; end if;

  for job in select s.id, s.current_revision_id as rev, q.total_pence
             from site s join quote_revision q on q.id=s.current_revision_id loop
    perform set_config('app.principal','demo-buyer',true);
    select r_work_order_id into order_id from accept_quote(job.id,job.rev,job.total_pence,job.rev::text);
    perform set_config('app.principal','demo-supervisor',true);
    perform handover_save(order_id,0,'[{"name":"Reception","complete":true}]'::jsonb,'Ready.');
    perform handover_publish(order_id,1);
  end loop;
  first_id := draft_contract_invoice(contract_id);
  replay_id := draft_contract_invoice(contract_id);
  if first_id is null or first_id is distinct from replay_id or (select count(*) from contract_invoice) <> 1 then
    raise exception 'Repeating invoice creation must return the same draft';
  end if;
  if not exists (select 1 from contract_invoice i where i.id=first_id
     and jsonb_array_length(i.lines)=3 and i.total_pence=(select sum((line->>'total_pence')::bigint) from jsonb_array_elements(i.lines) line)) then
    raise exception 'Invoice total must reconcile to all three site lines';
  end if;
end $$;
rollback;
