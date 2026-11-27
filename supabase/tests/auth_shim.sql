-- Minimal stand-in for the parts of Supabase that the migrations depend on, so that the schema and its
-- RLS policies can be tested on a plain PostgreSQL server (CI service container, local throwaway cluster).
-- Mirrors Supabase: roles anon / authenticated / service_role, auth.users, and auth.uid() / auth.jwt()
-- reading the `request.jwt.claims` setting. NEVER apply this to a real Supabase project.

do $$
begin
  if exists (select 1 from information_schema.schemata where schema_name = 'storage') then
    raise exception 'auth_shim.sql must not be applied to a real Supabase database';
  end if;
end;
$$;

do $$
begin
  create role anon nologin noinherit;
exception when duplicate_object then null;
end;
$$;
do $$
begin
  create role authenticated nologin noinherit;
exception when duplicate_object then null;
end;
$$;
do $$
begin
  create role service_role nologin noinherit bypassrls;
exception when duplicate_object then null;
end;
$$;

grant anon, authenticated, service_role to current_user;

create schema if not exists auth;
create schema if not exists extensions;
grant usage on schema auth to anon, authenticated, service_role;
grant usage on schema extensions to anon, authenticated, service_role;

create table if not exists auth.users (
  id                  uuid primary key,
  email               text,
  raw_user_meta_data  jsonb not null default '{}'::jsonb,
  created_at          timestamptz not null default now()
);

create or replace function auth.jwt() returns jsonb language sql stable as $$
  select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb
$$;

create or replace function auth.uid() returns uuid language sql stable as $$
  select coalesce(nullif(current_setting('request.jwt.claim.sub', true), ''),
                  nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')::uuid
$$;

create or replace function auth.role() returns text language sql stable as $$
  select coalesce(nullif(current_setting('request.jwt.claim.role', true), ''),
                  nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'role')
$$;

grant execute on all functions in schema auth to anon, authenticated, service_role;
