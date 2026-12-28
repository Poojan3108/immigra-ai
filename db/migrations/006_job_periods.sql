-- Job dates the person types in, for counting OPT unemployment days (T1.4). Dates only, no employer names.
create table public.job_periods (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    start_date date not null,
    -- Null while the job is ongoing.
    end_date date,
    created_at timestamptz not null default now(),
    constraint job_periods_in_order check (end_date is null or end_date >= start_date)
);

create index job_periods_user on public.job_periods (user_id);

alter table public.job_periods enable row level security;
revoke all on public.job_periods from anon, authenticated;
grant select, insert, delete on public.job_periods to authenticated;

create policy job_periods_own on public.job_periods
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));
