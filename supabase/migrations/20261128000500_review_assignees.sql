-- Planners need to know who can be assigned a review, but RLS rightly hides other users' role rows from them.
-- This narrow SECURITY DEFINER function exposes only active planners/administrators, and only to planners and
-- administrators, instead of widening the user_roles policy.

create or replace function public.review_assignees()
returns table (id uuid, email text, full_name text, role public.app_role)
language sql stable security definer set search_path = ''
as $$
  select p.id, p.email, p.full_name, r.role
  from public.profiles p
  join public.user_roles r on r.user_id = p.id
  where p.is_active
    and r.role in ('planner', 'admin')
    and public.has_any_role('planner', 'admin')
  order by p.full_name nulls last, p.email
$$;

revoke execute on function public.review_assignees() from public, anon;
grant execute on function public.review_assignees() to authenticated, service_role;
