-- Deadline reminders by email (T1.11). Off until the person turns them on.
create table public.reminder_settings (
    user_id uuid primary key references auth.users (id) on delete cascade,
    enabled boolean not null default false,
    -- A place name like America/Chicago, so "30 days away" uses the person's own date.
    time_zone text not null default 'America/New_York',
    updated_at timestamptz not null default now()
);

-- One row per reminder sent, so each one goes out once. deadline_hash hides which deadline it was.
create table public.reminders_sent (
    user_id uuid not null references auth.users (id) on delete cascade,
    deadline_hash text not null,
    days_before integer not null,
    sent_at timestamptz not null default now(),
    primary key (user_id, deadline_hash, days_before)
);

alter table public.reminder_settings enable row level security;
alter table public.reminders_sent enable row level security;
revoke all on public.reminder_settings, public.reminders_sent from anon, authenticated;
grant select, insert, update, delete on public.reminder_settings to authenticated;
grant select, insert on public.reminders_sent to authenticated;

create policy reminder_settings_own on public.reminder_settings
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

create policy reminders_sent_own on public.reminders_sent
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));
