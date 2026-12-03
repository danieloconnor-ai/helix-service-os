begin;
insert into site(id, name) values ('00000000-0000-0000-0000-0000000000a1', 'A'),
 ('00000000-0000-0000-0000-0000000000b1', 'B');
insert into site_member values
 ('00000000-0000-0000-0000-0000000000a1', 'staffA', 'staff'),
 ('00000000-0000-0000-0000-0000000000a1', 'custA', 'customer'),
 ('00000000-0000-0000-0000-0000000000b1', 'staffB', 'staff'),
 ('00000000-0000-0000-0000-0000000000b1', 'custB', 'customer');
do $$
declare sa uuid := '00000000-0000-0000-0000-0000000000a1'; r uuid; w uuid; v int;
 s1 record; s2 record; g record; n int;
 ar jsonb := jsonb_build_array(
 jsonb_build_object('name', 'Kitchen', 'complete', true),
 jsonb_build_object('name', 'Hall', 'complete', true),
 jsonb_build_object('name', 'Loft', 'complete', false));
 ar2 jsonb := jsonb_build_array(jsonb_build_object('name', 'Secret', 'complete', true));
begin
 perform set_config('app.principal', 'staffA', true);
 r := create_revision(sa, 100);
 perform set_config('app.principal', 'custA', true);
 select r_work_order_id into w from accept_quote(sa, r, 100, 'key-00001');
 if w is null then raise exception 'T0 FAIL: no accepted order'; end if;
 perform set_config('app.principal', 'staffA', true);
 v := handover_save(w, 0, ar, 'draft note');
 if v <> 1 then raise exception 'T1 FAIL'; end if;
 perform set_config('app.principal', 'custA', true);
 select count(*) into n from handover_read(w);
 if n <> 0 then raise exception 'T2 FAIL: draft visible'; end if;
 perform set_config('app.principal', 'staffA', true);
 select * into s1 from handover_publish(w, 1);
 if s1.r_version <> 1 or s1.r_replay then raise exception 'T3 FAIL'; end if;
 perform set_config('app.principal', 'custA', true);
 select * into g from handover_read(w);
 if g.r_version <> 1 or g.r_note <> 'draft note' or jsonb_array_length(g.r_areas) <> 3
 or (select count(*) from jsonb_array_elements(g.r_areas) e where (e->>'complete')::boolean) <> 2
 then raise exception 'T4 FAIL: published content'; end if;
 perform set_config('app.principal', 'staffA', true);
 select * into s2 from handover_publish(w, 1);
 select count(*) into n from handover_snapshot where work_order_id = w;
 if s2.r_snapshot <> s1.r_snapshot or not s2.r_replay or n <> 1 then
 raise exception 'T5 FAIL: replay'; end if;
 v := handover_save(w, 1, ar2, 'secret v2');
 if v <> 2 then raise exception 'T6 FAIL'; end if;
 perform set_config('app.principal', 'custA', true);
 select * into g from handover_read(w);
 if g.r_version <> 1 or g.r_note <> 'draft note' or jsonb_array_length(g.r_areas) <> 3 then
 raise exception 'T7 FAIL: draft leaked'; end if;
 perform set_config('app.principal', 'custB', true);
 begin perform * from handover_read(w); raise exception 'T8 FAIL';
 exception when sqlstate '42501' then null; end;
 perform set_config('app.principal', 'custA', true);
 begin perform handover_save(w, 2, ar2, 'x'); raise exception 'T9a FAIL';
 exception when sqlstate '42501' then null; end;
 begin perform * from handover_publish(w, 2); raise exception 'T9b FAIL';
 exception when sqlstate '42501' then null; end;
 perform set_config('app.principal', 'staffB', true);
 begin perform handover_save(w, 2, ar2, 'x'); raise exception 'T10 FAIL';
 exception when sqlstate '42501' then null; end;
 perform set_config('app.principal', 'staffA', true);
 begin perform handover_save(w, 1, ar2, 'late'); raise exception 'T11 FAIL';
 exception when sqlstate 'P0412' then null; end;
 begin perform handover_save(w, null, ar2, 'x'); raise exception 'T12a FAIL';
 exception when sqlstate '22023' then null; end;
 begin perform handover_save(w, 2, jsonb_build_array(), 'x'); raise exception 'T12b FAIL';
 exception when sqlstate '22023' then null; end;
 begin perform * from handover_publish(w, 3); raise exception 'T13 FAIL';
 exception when sqlstate 'P0412' then null; end;
 begin update handover_snapshot set client_note = 'x'; raise exception 'T14 FAIL';
 exception when sqlstate '55000' then null; end;
 raise notice 'ALL HANDOVER CHECKS PASSED';
end $$;
rollback;
