-- Fields shared between document types, such as status_or_class, are kept per type,
-- so saving an I-797 can't overwrite what the I-20 says.
drop index public.profile_fields_one_current;

create unique index profile_fields_one_current
    on public.profile_fields (user_id, field_key, coalesce(source_document_type, '')) where is_current;
