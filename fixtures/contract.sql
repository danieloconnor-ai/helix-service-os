-- Seed once in a fresh portfolio database, after applying db/*.sql in order.
begin;
select set_config('app.principal','demo-supervisor',true);
do $$
declare
  contract_key constant uuid := '00000000-0000-0000-0000-00000000c001';
  item record; site_key uuid;
begin
  insert into service_contract(id,name) values (contract_key,'London Estates');
  for item in select * from (values ('Northgate Court',184000),('Riverside Works',126500),('Canal Yard',95000)) as fixture(name,base) loop
    insert into site(name) values (item.name) returning id into site_key;
    insert into contract_site(contract_id,site_id) values (contract_key,site_key);
    insert into site_member values (site_key,'demo-supervisor','staff'),(site_key,'demo-buyer','customer');
    perform create_revision(site_key,gross_pence) from helix_quote_amounts(item.base,0,4250,2000);
  end loop;
end $$;
commit;
