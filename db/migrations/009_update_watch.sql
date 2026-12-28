-- Update alerts (Feature 6). Each run of a watcher is recorded, so a broken one raises an alarm rather
-- than going silent (A1.12). Holds no user data.
create table public.watcher_runs (
    id uuid primary key default gen_random_uuid(),
    watcher text not null,
    started_at timestamptz not null default now(),
    finished_at timestamptz,
    ok boolean,
    error_type text,
    documents integer,
    changes integer
);

-- One row per official change found (A1.1, A1.5). The unique key stops a change being recorded twice.
-- Every change waits for a person's review before any alert goes out (D27).
create table public.rule_changes (
    id uuid primary key default gen_random_uuid(),
    rule_id text not null,
    rule_title text not null,
    kind text not null check (kind in ('new_document', 'stage_change')),
    citation text not null,
    document_title text not null,
    url text not null,
    from_stage text,
    to_stage text not null,
    note text not null,
    published_on date,
    detected_on date not null,
    review_status text not null default 'pending' check (review_status in ('pending', 'approved', 'rejected')),
    reviewed_by text,
    reviewed_at timestamptz,
    unique (rule_id, kind, citation, to_stage)
);

alter table public.watcher_runs enable row level security;
alter table public.rule_changes enable row level security;
revoke all on public.watcher_runs, public.rule_changes from anon, authenticated;
-- Signed-in users can see a change only once a person has approved it.
grant select on public.rule_changes to authenticated;
create policy rule_changes_approved on public.rule_changes
    for select to authenticated using (review_status = 'approved');
