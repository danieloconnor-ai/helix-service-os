create table improvement_approval (
    contract_id uuid not null,
    source text not null,
    baseline_week date not null,
    approved_at timestamptz not null,
    approved_by text not null,
    follow_week date not null check (extract(isodow from follow_week)=1),
    before_text text not null,
    after_text text not null,
    primary key(contract_id,source),
    foreign key(contract_id,baseline_week) references weekly_review(contract_id,week_start)
);
create trigger improvement_approval_immutable before update or delete on improvement_approval
    for each row execute function forbid_change();
