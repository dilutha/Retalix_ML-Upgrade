-- Retalix Intelligence: private Supabase Storage buckets for datasets and reports.
--
-- Raw CSV/Parquet uploads and generated reports live here. MLflow artefacts do NOT: MLflow needs an
-- S3-compatible artifact store with its own credentials (MinIO locally, S3 in AWS). See docs/MLOPS_ARCHITECTURE.md.
-- Writes happen only through the service identity (ingestion job); there is no insert policy for users.
-- The block is skipped on a plain PostgreSQL instance without the storage schema (CI migration tests).

do $$
begin
  if not exists (select 1 from information_schema.schemata where schema_name = 'storage') then
    raise notice 'storage schema not present; skipping bucket setup';
    return;
  end if;

  insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
  values
    ('datasets', 'datasets', false, 52428800,
     array['text/csv', 'application/octet-stream', 'application/vnd.apache.parquet',
           'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet']),
    ('reports', 'reports', false, 52428800,
     array['application/json', 'text/csv', 'image/png', 'application/pdf'])
  on conflict (id) do nothing;

  execute $policy$
    create policy "analysts read datasets bucket" on storage.objects for select to authenticated
      using (bucket_id = 'datasets' and (select public.has_any_role('admin', 'analyst')))
  $policy$;
  execute $policy$
    create policy "active users read reports bucket" on storage.objects for select to authenticated
      using (bucket_id = 'reports' and (select public.is_active_user()))
  $policy$;
end;
$$;
