begin;
create table survey_change (
    revision_id uuid primary key references quote_revision,
    extra_sqm integer not null check (extra_sqm between 1 and 2000)
);
create table weekly_review (
    contract_id uuid not null references service_contract,
    week_start date not null check (extract(isodow from week_start)=1),
    report jsonb not null,
    primary key(contract_id,week_start)
);
create trigger weekly_review_immutable before update or delete on weekly_review
    for each row execute function forbid_change();
commit;
