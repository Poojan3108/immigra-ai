-- Searchable pieces of source_documents, because some sections are far too long to search or cite whole.
create extension if not exists vector with schema extensions;

alter table public.source_documents add column indexed_hash text;

create table public.source_passages (
    id uuid primary key default gen_random_uuid(),
    document_id uuid not null references public.source_documents (id) on delete cascade,
    position integer not null,
    body text not null,
    embedding extensions.vector(384) not null,
    search_text tsvector generated always as (to_tsvector('english', body)) stored,
    unique (document_id, position)
);

create index source_passages_embedding on public.source_passages
    using hnsw (embedding extensions.vector_cosine_ops);
create index source_passages_search_text on public.source_passages using gin (search_text);

alter table public.source_passages enable row level security;

revoke all on public.source_passages from anon, authenticated;
grant select on public.source_passages to authenticated;

create policy source_passages_read on public.source_passages
    for select to authenticated using (true);
