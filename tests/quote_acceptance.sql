begin;
insert into site(id, name) values ('00000000-0000-0000-0000-0000000000a1', 't');
insert into site_member values
 ('00000000-0000-0000-0000-0000000000a1','staff1','staff'),
 ('00000000-0000-0000-0000-0000000000a1','cust1','customer'),
 ('00000000-0000-0000-0000-0000000000a1','cust2','customer');
do $$
declare s uuid := '00000000-0000-0000-0000-0000000000a1'; r uuid;
 a record; b record; c record; d record; n int;
begin
 perform set_config('app.principal','staff1',true);
 r := create_revision(s, 25000);
 perform set_config('app.principal','cust1',true);
 -- R1 NULL total rejected with 22023, nothing written
 begin perform * from accept_quote(s, r, null, 'key-00001'); raise exception 'R1 FAIL';
 exception when sqlstate '22023' then null; end;
 -- R2 NULL key, short key, NULL revision, negative total all rejected
 begin perform * from accept_quote(s, r, 25000, null); raise exception 'R2a FAIL';
 exception when sqlstate '22023' then null; end;
 begin perform * from accept_quote(s, r, 25000, 'short'); raise exception 'R2b FAIL';
 exception when sqlstate '22023' then null; end;
 begin perform * from accept_quote(s, null, 25000, 'key-00001'); raise exception 'R2c FAIL';
 exception when sqlstate '22023' then null; end;
 begin perform * from accept_quote(s, r, -1, 'key-00001'); raise exception 'R2d FAIL';
 exception when sqlstate '22023' then null; end;
 select count(*) into n from acceptance;
 if n <> 0 then raise exception 'R2 FAIL: rejected calls wrote % rows', n; end if;
 -- R3 normal accept
 select * into a from accept_quote(s, r, 25000, 'key-00001');
 if a.r_outcome <> 'accepted' or a.r_work_order_id is null or a.r_replay then
 raise exception 'R3 FAIL'; end if;
 -- R4 fresh duplicate by another customer returns the same work order
 perform set_config('app.principal','cust2',true);
 select * into b from accept_quote(s, r, 25000, 'key-00002');
 if b.r_outcome <> 'already_accepted' or b.r_work_order_id is distinct from a.r_work_order_id
 or b.r_replay then raise exception 'R4 FAIL'; end if;
 -- R5 replay of the duplicate returns the same work order
 select * into c from accept_quote(s, r, 25000, 'key-00002');
 if c.r_outcome <> 'already_accepted' or c.r_work_order_id is distinct from a.r_work_order_id
 or not c.r_replay then raise exception 'R5 FAIL'; end if;
 -- R6 same key, different payload: conflict P0409
 begin perform * from accept_quote(s, r, 24999, 'key-00002'); raise exception 'R6 FAIL';
 exception when sqlstate 'P0409' then null; end;
 -- R7 altered total with a new key is held, no work order
 select * into d from accept_quote(s, r, 1, 'key-00003');
 if d.r_outcome <> 'held_altered' or d.r_work_order_id is not null then
 raise exception 'R7 FAIL'; end if;
 -- R8 final counts
 select count(*) into n from work_order;
 if n <> 1 then raise exception 'R8 FAIL: % work orders', n; end if;
 select count(*) into n from acceptance;
 if n <> 3 then raise exception 'R8 FAIL: % acceptances', n; end if;
 raise notice 'ALL REGRESSION CHECKS PASSED';
end $$;
rollback;
