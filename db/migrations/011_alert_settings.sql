-- Alert choices and email delivery (A1.10). Off until the person turns them on.
create table public.alert_settings (
    user_id uuid primary key references auth.users (id) on delete cascade,
    -- Every approved change, not only those naming a status in the person's documents.
    all_changes boolean not null default false,
    email boolean not null default false,
    -- Only changes approved after email was turned on are emailed, so turning it on sends no backlog.
    email_since timestamptz,
    updated_at timestamptz not null default now()
);

-- One row per change emailed to a person, so each goes out once.
create table public.alerts_sent (
    user_id uuid not null references auth.users (id) on delete cascade,
    change_id uuid not null references public.rule_changes (id) on delete cascade,
    sent_at timestamptz not null default now(),
    primary key (user_id, change_id)
);

alter table public.alert_settings enable row level security;
alter table public.alerts_sent enable row level security;
revoke all on public.alert_settings, public.alerts_sent from anon, authenticated;
grant select, insert, update, delete on public.alert_settings to authenticated;
grant select, insert on public.alerts_sent to authenticated;

create policy alert_settings_own on public.alert_settings
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

create policy alerts_sent_own on public.alerts_sent
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));
