-- Status and field names are data, so a new status needs new rows and no new tables.

create table public.status_types (
    code text primary key,
    name text not null,
    status_group text not null
);

create table public.user_statuses (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    status_code text not null references public.status_types (code),
    is_current boolean not null default true,
    confirmed_at timestamptz not null,
    created_at timestamptz not null default now()
);

create unique index user_statuses_one_current
    on public.user_statuses (user_id, status_code) where is_current;

-- Holds confirmed values only. There is deliberately no default for confirmed_at and no
-- column for a raw file. value_text covers non-dates such as an I-94 reading "D/S".
create table public.profile_fields (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    field_key text not null,
    value_text text,
    value_date date,
    source_document_type text,
    source_document_group uuid,
    is_current boolean not null default true,
    confirmed_at timestamptz not null,
    created_at timestamptz not null default now(),
    constraint profile_fields_one_value check (num_nonnulls(value_text, value_date) = 1)
);

create unique index profile_fields_one_current
    on public.profile_fields (user_id, field_key) where is_current;

alter table public.status_types enable row level security;
alter table public.user_statuses enable row level security;
alter table public.profile_fields enable row level security;

revoke all on public.status_types, public.user_statuses, public.profile_fields from anon, authenticated;
grant select on public.status_types to authenticated;
grant select, insert, update, delete on public.user_statuses, public.profile_fields to authenticated;

create policy status_types_read on public.status_types
    for select to authenticated using (true);

create policy user_statuses_own on public.user_statuses
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

create policy profile_fields_own on public.profile_fields
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

insert into public.status_types (code, name, status_group) values
    ('F-1', 'F-1 student', 'Students and exchange'),
    ('F-1-OPT', 'F-1 on OPT', 'Students and exchange'),
    ('F-1-STEM-OPT', 'F-1 on STEM OPT', 'Students and exchange'),
    ('F-2', 'F-2 dependent', 'Students and exchange'),
    ('M-1', 'M-1 vocational student', 'Students and exchange'),
    ('M-2', 'M-2 dependent', 'Students and exchange'),
    ('J-1', 'J-1 exchange visitor', 'Students and exchange'),
    ('J-2', 'J-2 dependent', 'Students and exchange'),
    ('H-1B', 'H-1B specialty occupation worker', 'Work'),
    ('H-2A', 'H-2A agricultural worker', 'Work'),
    ('H-2B', 'H-2B non-agricultural worker', 'Work'),
    ('H-3', 'H-3 trainee', 'Work'),
    ('H-4', 'H-4 dependent', 'Work'),
    ('L-1', 'L-1 intracompany transferee', 'Work'),
    ('L-2', 'L-2 dependent', 'Work'),
    ('O-1', 'O-1 extraordinary ability', 'Work'),
    ('O-3', 'O-3 dependent', 'Work'),
    ('P', 'P athlete or entertainer', 'Work'),
    ('R', 'R religious worker', 'Work'),
    ('TN', 'TN professional', 'Work'),
    ('TD', 'TD dependent', 'Work'),
    ('E-1', 'E-1 treaty trader', 'Work'),
    ('E-2', 'E-2 treaty investor', 'Work'),
    ('E-3', 'E-3 specialty occupation worker', 'Work'),
    ('B-1', 'B-1 business visitor', 'Visitors and transit'),
    ('B-2', 'B-2 tourist', 'Visitors and transit'),
    ('VWP', 'ESTA or Visa Waiver', 'Visitors and transit'),
    ('C', 'C transit', 'Visitors and transit'),
    ('D', 'D crew member', 'Visitors and transit'),
    ('K-1', 'K-1 fiancé(e)', 'Family and fiancé(e)'),
    ('K-3', 'K-3 spouse', 'Family and fiancé(e)'),
    ('V', 'V family member', 'Family and fiancé(e)'),
    ('PENDING-FAMILY', 'Pending family petition', 'Family and fiancé(e)'),
    ('PENDING-I-140', 'Pending I-140', 'Green card path'),
    ('PENDING-I-485', 'Pending I-485', 'Green card path'),
    ('CPR', 'Conditional permanent resident', 'Green card path'),
    ('LPR', 'Lawful permanent resident', 'Green card path'),
    ('N-400-APPLICANT', 'Naturalization applicant', 'Green card path'),
    ('ASYLUM-SEEKER', 'Asylum seeker', 'Humanitarian'),
    ('ASYLEE', 'Asylee', 'Humanitarian'),
    ('REFUGEE', 'Refugee', 'Humanitarian'),
    ('TPS', 'Temporary Protected Status', 'Humanitarian'),
    ('DACA', 'DACA', 'Humanitarian'),
    ('PAROLEE', 'Parolee', 'Humanitarian'),
    ('U', 'U status', 'Humanitarian'),
    ('T', 'T status', 'Humanitarian'),
    ('VAWA', 'VAWA self-petitioner', 'Humanitarian'),
    ('SIJ', 'Special Immigrant Juvenile', 'Humanitarian'),
    ('A', 'A diplomatic', 'Diplomatic and other'),
    ('G', 'G international organization', 'Diplomatic and other'),
    ('I', 'I media', 'Diplomatic and other'),
    ('NATO', 'NATO', 'Diplomatic and other'),
    ('S', 'S witness or informant', 'Diplomatic and other'),
    ('OUT-OF-STATUS', 'Out of status', 'No current status'),
    ('OVERSTAY', 'Overstayed', 'No current status'),
    ('UNDOCUMENTED', 'Undocumented', 'No current status'),
    ('REMOVAL-PROCEEDINGS', 'In removal proceedings', 'No current status');
