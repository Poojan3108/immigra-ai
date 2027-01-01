-- Trips the person chose to save (D28): dates, destination and return port. The answers to the plan's risk
-- questions (pending I-485, advance parole, past overstays or proceedings) are never stored.
create table public.travel_plans (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    leave_on date not null,
    return_on date not null,
    destination text not null default '' check (char_length(destination) <= 80),
    return_port text not null default '' check (char_length(return_port) <= 80),
    created_at timestamptz not null default now(),
    constraint travel_plans_in_order check (return_on >= leave_on)
);

create index travel_plans_user on public.travel_plans (user_id);

alter table public.travel_plans enable row level security;
revoke all on public.travel_plans from anon, authenticated;
grant select, insert, delete on public.travel_plans to authenticated;

create policy travel_plans_own on public.travel_plans
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));
