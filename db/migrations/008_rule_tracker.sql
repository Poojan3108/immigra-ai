-- The rule tracker (R1.3): each rule's documents, from which app/rule_tracker.py works out one stage
-- that every feature shares. Public rule data, so it holds no user data.
create table public.rules (
    id text primary key,
    title text not null,
    summary text not null default '',
    -- Regulation identifier numbers, so a reviewed entry can name the rule by any of them.
    rins text[] not null default '{}',
    -- Sections a reviewed court order or action names, such as 8 CFR 214.2.
    affects text[] not null default '{}',
    updated_at timestamptz not null
);

create table public.rule_documents (
    rule_id text not null references public.rules (id) on delete cascade,
    position integer not null,
    kind text not null check (kind in (
        'proposed_rule', 'final_rule', 'correction', 'date_change', 'withdrawal', 'other',
        'effective_date', 'presidential_action', 'announcement', 'court_order'
    )),
    citation text not null,
    title text not null,
    action text not null default '',
    url text not null,
    published_on date not null,
    effective_on date,
    -- The day a court order stopped applying, once it has.
    ends_on date,
    -- Court orders: where and for whom the order applies.
    court text,
    scope text,
    -- Reviewed entries only: who read the document, and when.
    checked_by text,
    checked_on date,
    primary key (rule_id, position)
);

alter table public.rules enable row level security;
alter table public.rule_documents enable row level security;
revoke all on public.rules, public.rule_documents from anon, authenticated;
grant select on public.rules, public.rule_documents to authenticated;

create policy rules_read on public.rules for select to authenticated using (true);
create policy rule_documents_read on public.rule_documents for select to authenticated using (true);
