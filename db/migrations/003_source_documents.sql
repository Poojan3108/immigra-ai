-- Official text the assistant can cite. Public law, so it holds no user data.
create table public.source_documents (
    id uuid primary key default gen_random_uuid(),
    source_id text not null,
    citation text not null,
    title text not null,
    url text not null,
    body text not null,
    content_hash text not null,
    -- Pending rules must never be presented as rules in effect.
    legal_status text not null check (
        legal_status in ('in_effect', 'final_not_effective', 'proposed', 'blocked', 'announced', 'superseded')
    ),
    source_as_of date,
    retrieved_at timestamptz not null,
    unique (source_id, citation)
);

alter table public.source_documents enable row level security;

revoke all on public.source_documents from anon, authenticated;
grant select on public.source_documents to authenticated;

create policy source_documents_read on public.source_documents
    for select to authenticated using (true);
