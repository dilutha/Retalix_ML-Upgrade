-- Retalix Intelligence: authentication hooks, role helpers, privileges and Row Level Security.
--
-- How the layers fit together
-- 1. Supabase Auth issues a JWT whose `sub` is auth.users.id.
-- 2. The FastAPI backend verifies the JWT itself, then runs user-initiated queries inside a transaction with
--    `set local role authenticated` and `request.jwt.claims` set to the verified claims. auth.uid() therefore
--    returns the caller and every policy below applies to backend queries too.
-- 3. The anon key is public, so these policies are also what protects the tables from direct PostgREST access.
-- 4. Background jobs (ingestion, scoring, monitoring, registry sync) use the service identity, which bypasses RLS.

-- ---------------------------------------------------------------------------------------------
-- Role helpers. SECURITY DEFINER so policies can read user_roles without recursive RLS checks.
-- ---------------------------------------------------------------------------------------------
create or replace function public.current_app_role()
returns public.app_role
language sql stable security definer set search_path = ''
as $$
  select r.role
  from public.user_roles r
  join public.profiles p on p.id = r.user_id
  where r.user_id = auth.uid() and p.is_active
$$;

create or replace function public.has_any_role(variadic roles public.app_role[])
returns boolean
language sql stable security definer set search_path = ''
as $$
  select coalesce(public.current_app_role() = any (roles), false)
$$;

create or replace function public.is_active_user()
returns boolean
language sql stable security definer set search_path = ''
as $$
  select public.current_app_role() is not null
$$;

-- ---------------------------------------------------------------------------------------------
-- New users get a profile and the least-privileged role. Administrators promote them.
-- ---------------------------------------------------------------------------------------------
create or replace function public.handle_new_user()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  insert into public.profiles (id, email, full_name)
  values (new.id, coalesce(new.email, new.id::text), nullif(new.raw_user_meta_data ->> 'full_name', ''))
  on conflict (id) do nothing;
  insert into public.user_roles (user_id, role) values (new.id, 'viewer') on conflict (user_id) do nothing;
  return new;
end;
$$;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- Only administrators may change is_active; users may only edit their own name.
create or replace function public.guard_profile_update()
returns trigger
language plpgsql set search_path = ''
as $$
begin
  if auth.uid() is null then  -- service identity
    return new;
  end if;
  if new.id <> old.id or new.email <> old.email then
    raise exception 'profile id and email are managed by Supabase Auth' using errcode = 'insufficient_privilege';
  end if;
  if new.is_active is distinct from old.is_active and not public.has_any_role('admin') then
    raise exception 'only administrators can activate or deactivate users' using errcode = 'insufficient_privilege';
  end if;
  if new.is_active is distinct from old.is_active and new.id = auth.uid() then
    raise exception 'administrators cannot deactivate themselves' using errcode = 'insufficient_privilege';
  end if;
  return new;
end;
$$;
create trigger profiles_guard before update on public.profiles
  for each row execute function public.guard_profile_update();

-- An administrator cannot remove their own admin role (prevents locking the system out).
create or replace function public.guard_role_change()
returns trigger
language plpgsql set search_path = ''
as $$
begin
  if auth.uid() is not null and old.user_id = auth.uid() and old.role = 'admin'
     and (tg_op = 'DELETE' or new.role <> 'admin') then
    raise exception 'administrators cannot remove their own admin role' using errcode = 'insufficient_privilege';
  end if;
  if tg_op = 'UPDATE' then
    new.granted_by := coalesce(auth.uid(), new.granted_by);
    new.granted_at := now();
    return new;
  end if;
  return old;
end;
$$;
create trigger user_roles_guard before update or delete on public.user_roles
  for each row execute function public.guard_role_change();

-- ---------------------------------------------------------------------------------------------
-- Privileges. Nothing is available to anon. Authenticated users get only what the policies need;
-- column lists stop users editing fields owned by the system (e.g. a review's prediction snapshot).
-- ---------------------------------------------------------------------------------------------
revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke execute on all functions in schema public from anon;

grant usage on schema public to authenticated, service_role;
grant all on all tables in schema public to service_role;
grant all on all sequences in schema public to service_role;

grant select on
  public.catalogue_editions, public.suppliers, public.product_categories, public.departments, public.products,
  public.product_edition_records, public.product_predictions, public.prediction_explanations,
  public.model_versions, public.model_evaluations, public.model_monitoring_runs, public.drift_metrics,
  public.datasets, public.data_ingestion_runs, public.planner_reviews, public.planner_review_history,
  public.profiles, public.user_roles, public.audit_logs, public.notifications
to authenticated;

grant update (full_name, is_active) on public.profiles to authenticated;
grant insert, update (role), delete on public.user_roles to authenticated;
grant insert (edition_number, product_key, prediction_id, status, decision, override_reason, decision_note,
              assigned_to, created_by, due_date)
  on public.planner_reviews to authenticated;
grant update (status, decision, override_reason, decision_note, assigned_to, due_date)
  on public.planner_reviews to authenticated;
grant insert (review_id, event_type, comment, actor_id) on public.planner_review_history to authenticated;
grant usage on sequence public.planner_review_history_id_seq to authenticated;
grant update (read_at) on public.notifications to authenticated;

grant execute on function public.current_app_role(), public.has_any_role(public.app_role[]),
  public.is_active_user() to authenticated, service_role;

-- ---------------------------------------------------------------------------------------------
-- Row Level Security
-- ---------------------------------------------------------------------------------------------
alter table public.profiles enable row level security;
alter table public.user_roles enable row level security;
alter table public.catalogue_editions enable row level security;
alter table public.suppliers enable row level security;
alter table public.product_categories enable row level security;
alter table public.departments enable row level security;
alter table public.products enable row level security;
alter table public.product_edition_records enable row level security;
alter table public.model_versions enable row level security;
alter table public.model_evaluations enable row level security;
alter table public.product_predictions enable row level security;
alter table public.prediction_explanations enable row level security;
alter table public.planner_reviews enable row level security;
alter table public.planner_review_history enable row level security;
alter table public.model_monitoring_runs enable row level security;
alter table public.drift_metrics enable row level security;
alter table public.datasets enable row level security;
alter table public.data_ingestion_runs enable row level security;
alter table public.audit_logs enable row level security;
alter table public.notifications enable row level security;

-- Catalogue, predictions and the model summary: readable by every active user (viewer and above).
create policy "active users read editions" on public.catalogue_editions for select to authenticated
  using ((select public.is_active_user()));
create policy "active users read suppliers" on public.suppliers for select to authenticated
  using ((select public.is_active_user()));
create policy "active users read categories" on public.product_categories for select to authenticated
  using ((select public.is_active_user()));
create policy "active users read departments" on public.departments for select to authenticated
  using ((select public.is_active_user()));
create policy "active users read products" on public.products for select to authenticated
  using ((select public.is_active_user()));
create policy "active users read product editions" on public.product_edition_records for select to authenticated
  using ((select public.is_active_user()));
create policy "active users read predictions" on public.product_predictions for select to authenticated
  using ((select public.is_active_user()));
create policy "active users read explanations" on public.prediction_explanations for select to authenticated
  using ((select public.is_active_user()));
create policy "active users read model versions" on public.model_versions for select to authenticated
  using ((select public.is_active_user()));
create policy "active users read monitoring runs" on public.model_monitoring_runs for select to authenticated
  using ((select public.is_active_user()));

-- Detailed model evaluation, drift and data lineage: analysts, planners and administrators.
create policy "analysts read evaluations" on public.model_evaluations for select to authenticated
  using ((select public.has_any_role('admin', 'analyst', 'planner')));
create policy "analysts read drift" on public.drift_metrics for select to authenticated
  using ((select public.has_any_role('admin', 'analyst', 'planner')));
create policy "analysts read datasets" on public.datasets for select to authenticated
  using ((select public.has_any_role('admin', 'analyst')));
create policy "analysts read ingestion runs" on public.data_ingestion_runs for select to authenticated
  using ((select public.has_any_role('admin', 'analyst')));

-- Planner reviews: everyone active can read; planners and administrators create and update.
create policy "active users read reviews" on public.planner_reviews for select to authenticated
  using ((select public.is_active_user()));
create policy "planners create reviews" on public.planner_reviews for insert to authenticated
  with check ((select public.has_any_role('admin', 'planner')) and created_by = (select auth.uid()));
create policy "planners update reviews" on public.planner_reviews for update to authenticated
  using ((select public.has_any_role('admin', 'planner')))
  with check ((select public.has_any_role('admin', 'planner')));

create policy "active users read review history" on public.planner_review_history for select to authenticated
  using ((select public.is_active_user()));
create policy "planners add comments" on public.planner_review_history for insert to authenticated
  with check ((select public.has_any_role('admin', 'planner')) and event_type = 'comment'
              and actor_id = (select auth.uid()));

-- Profiles: users see themselves; planners and administrators see everyone (needed for assignment).
create policy "read own or managed profiles" on public.profiles for select to authenticated
  using (id = (select auth.uid()) or (select public.has_any_role('admin', 'planner')));
create policy "update own profile" on public.profiles for update to authenticated
  using (id = (select auth.uid()) or (select public.has_any_role('admin')))
  with check (id = (select auth.uid()) or (select public.has_any_role('admin')));

-- Roles: users see their own; administrators manage all.
create policy "read own role or admin" on public.user_roles for select to authenticated
  using (user_id = (select auth.uid()) or (select public.has_any_role('admin')));
create policy "admins grant roles" on public.user_roles for insert to authenticated
  with check ((select public.has_any_role('admin')));
create policy "admins change roles" on public.user_roles for update to authenticated
  using ((select public.has_any_role('admin'))) with check ((select public.has_any_role('admin')));
create policy "admins revoke roles" on public.user_roles for delete to authenticated
  using ((select public.has_any_role('admin')));

-- Audit log: administrators only; rows are written by SECURITY DEFINER triggers.
create policy "admins read audit log" on public.audit_logs for select to authenticated
  using ((select public.has_any_role('admin')));

-- Notifications: private to their recipient.
create policy "read own notifications" on public.notifications for select to authenticated
  using (user_id = (select auth.uid()));
create policy "mark own notifications read" on public.notifications for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
