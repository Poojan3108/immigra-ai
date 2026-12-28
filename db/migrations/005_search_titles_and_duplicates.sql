-- Section titles count more in word search, because a question often names the subject a title states.
alter table public.source_passages add column heading text not null default '';

update public.source_passages p
set heading = d.citation || ' ' || d.title
from public.source_documents d
where d.id = p.document_id;

alter table public.source_passages drop column search_text;
alter table public.source_passages add column search_text tsvector generated always as (
    setweight(to_tsvector('english', heading), 'A') || setweight(to_tsvector('english', body), 'B')
) stored;
create index source_passages_search_text on public.source_passages using gin (search_text);

-- EOIR's chapter of 8 CFR repeats many DHS sections word for word (1216.5 copies 216.5), and
-- the copies crowd results. They're kept, but marked so search can skip them.
alter table public.source_documents add column duplicate_of text;
