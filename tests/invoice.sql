begin;
do $$
declare
  site_a uuid; site_b uuid; revision uuid; job uuid; invoice uuid; gross bigint;
begin
  insert into site(name) values ('Riverside') returning id into site_a;
  insert into site(name) values ('Northgate') returning id into site_b;
  insert into site_member values (site_a,'surveyor','staff'), (site_a,'buyer','customer'), (site_b,'other','staff');
  perform set_config('app.principal','surveyor',true);
  select gross_pence into strict gross from helix_quote_amounts(126500,100,4250,2000);
  revision := create_revision(site_a,gross);
  perform set_config('app.principal','buyer',true);
  select r_work_order_id into strict job from accept_quote(site_a,revision,gross,'invoice-fixture');
  perform set_config('app.principal','surveyor',true);
  begin
    perform make_invoice_draft(job);
    raise exception using errcode='XX000', message='unpublished handover permitted';
  exception when sqlstate 'P0001' then null; end;
  perform handover_save(job,0,'[{"name":"Floor","complete":false}]','In progress');
  perform handover_publish(job,1);
  begin
    perform make_invoice_draft(job);
    raise exception using errcode='XX000', message='partial handover permitted';
  exception when sqlstate 'P0001' then null; end;
  perform handover_save(job,1,'[{"name":"Floor","complete":true}]','Signed off');
  perform handover_publish(job,2);
  invoice := make_invoice_draft(job);
  if invoice is null or make_invoice_draft(job) is distinct from invoice or
     (select total_pence from invoice_draft where id=invoice) is distinct from 661800 then
    raise exception 'incorrect price or duplicate invoice';
  end if;
  perform set_config('app.principal','other',true);
  begin
    perform make_invoice_draft(job);
    raise exception 'other site disclosed invoice';
  exception when insufficient_privilege then null; end;
  perform set_config('app.principal','buyer',true);
  begin
    perform make_invoice_draft(job);
    raise exception 'customer can draft invoice';
  exception when insufficient_privilege then null; end;
end $$;
rollback;
