-- What each official change means (A1.7, A1.8). Written by the model from the source text, checked by code
-- quote by quote, and read by a person before approval (D27). Public law only, so no user data.
alter table public.rule_changes
    -- The official text the explanation was written from, so every quote can be checked against it later.
    add column source_text text not null default '',
    -- Status codes from public.status_types that the source names, each backed by a checked quote.
    add column statuses text[] not null default '{}',
    -- {"statuses": [{code, quote}], "summary": [{text, quote}], "do": [...], "dont": [...], "stage": [text]}
    add column explanation jsonb,
    add column explained_at timestamptz;
