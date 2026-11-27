-- Retalix Intelligence: planner workflow integrity, review history, audit trail and notifications.

-- ---------------------------------------------------------------------------------------------
-- Generic audit trigger. TG_ARGV[0] names the primary-key column.
-- ---------------------------------------------------------------------------------------------
create or replace function public.audit_row_change()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  key_column text := tg_argv[0];
  row_after jsonb := case when tg_op = 'DELETE' then null else to_jsonb(new) end;
  row_before jsonb := case when tg_op = 'INSERT' then null else to_jsonb(old) end;
begin
  if tg_op = 'UPDATE' and row_after = row_before then
    return new;
  end if;
  insert into public.audit_logs (actor_id, action, entity_type, entity_id, before, after)
  values (auth.uid(), lower(tg_op), tg_table_name,
          coalesce(row_after ->> key_column, row_before ->> key_column), row_before, row_after);
  return coalesce(new, old);
end;
$$;

create trigger audit_user_roles after insert or update or delete on public.user_roles
  for each row execute function public.audit_row_change('user_id');
create trigger audit_profiles after update of is_active on public.profiles
  for each row execute function public.audit_row_change('id');
create trigger audit_model_versions after insert or update on public.model_versions
  for each row execute function public.audit_row_change('id');
create trigger audit_planner_reviews after insert or update on public.planner_reviews
  for each row execute function public.audit_row_change('id');

-- ---------------------------------------------------------------------------------------------
-- Review integrity: the review must point at a prediction for the same product-edition, and the
-- override flag is derived from the ML output, never supplied by the client.
-- ---------------------------------------------------------------------------------------------
create or replace function public.prepare_planner_review()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  pred record;
begin
  select edition_number, product_key, flagged into pred
  from public.product_predictions where id = new.prediction_id;
  if not found then
    raise exception 'prediction % does not exist', new.prediction_id using errcode = 'foreign_key_violation';
  end if;
  if pred.edition_number <> new.edition_number or pred.product_key <> new.product_key then
    raise exception 'prediction % belongs to a different product-edition', new.prediction_id
      using errcode = 'check_violation';
  end if;

  new.is_override := case new.decision
                       when 'retain' then pred.flagged
                       when 'discontinue' then not pred.flagged
                       else false
                     end;
  if not new.is_override then
    new.override_reason := null;
  end if;

  if tg_op = 'INSERT' then
    if new.decision is not null then
      new.decided_by := coalesce(auth.uid(), new.created_by);
      new.decided_at := now();
    end if;
  else
    if new.prediction_id <> old.prediction_id or new.edition_number <> old.edition_number
       or new.product_key <> old.product_key or new.created_by <> old.created_by then
      raise exception 'the reviewed product and its ML prediction snapshot cannot be changed'
        using errcode = 'check_violation';
    end if;
    if new.decision is distinct from old.decision then
      new.decided_by := case when new.decision is null then null else auth.uid() end;
      new.decided_at := case when new.decision is null then null else now() end;
    end if;
    new.updated_at := now();
  end if;
  return new;
end;
$$;

create trigger planner_reviews_prepare before insert or update on public.planner_reviews
  for each row execute function public.prepare_planner_review();

-- ---------------------------------------------------------------------------------------------
-- Append-only review history and notifications, written by the database so they cannot be skipped.
-- ---------------------------------------------------------------------------------------------
create or replace function public.record_review_history()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  actor uuid := coalesce(auth.uid(), new.created_by);
begin
  if tg_op = 'INSERT' then
    insert into public.planner_review_history (review_id, event_type, to_status, actor_id)
    values (new.id, 'created', new.status, actor);
  elsif new.status is distinct from old.status then
    insert into public.planner_review_history (review_id, event_type, from_status, to_status, actor_id)
    values (new.id, 'status_changed', old.status, new.status, actor);
  end if;

  if new.assigned_to is not null and (tg_op = 'INSERT' or new.assigned_to is distinct from old.assigned_to) then
    insert into public.planner_review_history (review_id, event_type, assigned_to, actor_id)
    values (new.id, 'assigned', new.assigned_to, actor);
    if new.assigned_to <> actor then
      insert into public.notifications (user_id, kind, title, body, link)
      values (new.assigned_to, 'review_assigned',
              format('Product %s (edition %s) assigned to you', new.product_key, new.edition_number),
              'A product has been assigned to you for catalogue review.',
              format('/reviews?review=%s', new.id));
    end if;
  end if;

  if new.decision is not null and (tg_op = 'INSERT' or new.decision is distinct from old.decision) then
    insert into public.planner_review_history (review_id, event_type, decision, is_override, comment, actor_id)
    values (new.id, 'decision_recorded', new.decision, new.is_override,
            nullif(concat_ws(' | ', new.decision_note, new.override_reason), ''), actor);
  end if;

  if new.status = 'escalated' and (tg_op = 'INSERT' or old.status <> 'escalated') then
    insert into public.notifications (user_id, kind, title, body, link)
    select r.user_id, 'review_escalated',
           format('Review escalated: product %s (edition %s)', new.product_key, new.edition_number),
           'A planner review was escalated and needs attention.', format('/reviews?review=%s', new.id)
    from public.user_roles r join public.profiles p on p.id = r.user_id
    where r.role = 'admin' and p.is_active and r.user_id <> actor;
  end if;
  return new;
end;
$$;

create trigger planner_reviews_history after insert or update on public.planner_reviews
  for each row execute function public.record_review_history();

-- History rows are immutable.
create or replace function public.reject_history_change()
returns trigger language plpgsql set search_path = '' as $$
begin
  raise exception 'review history is append-only' using errcode = 'insufficient_privilege';
end;
$$;
create trigger planner_review_history_immutable before update or delete on public.planner_review_history
  for each row execute function public.reject_history_change();

-- Audit log rows are immutable.
create trigger audit_logs_immutable before update or delete on public.audit_logs
  for each row execute function public.reject_history_change();

-- Notify active administrators and analysts when a monitoring run raises a warning or critical alert.
create or replace function public.notify_monitoring_alert()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if new.status = 'succeeded' and new.alert_level in ('warning', 'critical')
     and (tg_op = 'INSERT' or old.status is distinct from new.status) then
    insert into public.notifications (user_id, kind, title, body, link)
    select r.user_id, 'monitoring_alert',
           format('Monitoring %s for edition %s', new.alert_level, new.edition_number),
           format('%s alert(s) raised by the %s monitoring run.', jsonb_array_length(new.alerts), new.run_type),
           '/monitoring'
    from public.user_roles r join public.profiles p on p.id = r.user_id
    where r.role in ('admin', 'analyst') and p.is_active;
  end if;
  return new;
end;
$$;
create trigger monitoring_runs_notify after insert or update on public.model_monitoring_runs
  for each row execute function public.notify_monitoring_alert();
