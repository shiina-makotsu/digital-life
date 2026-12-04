
INSERT INTO public.sleep_settlements (character_id, cycle_id, started_at, ended_at)
SELECT character_id, sleep_cycle, sleep_since,
    greatest(current_timestamp, world_anchor, settled_at, sleep_since)
FROM public.characters
WHERE sleep_cycle IS NOT NULL AND sleep_since IS NOT NULL AND sleep_phase <> 'awake'
ON CONFLICT DO NOTHING;

UPDATE public.characters
SET
    runtime_epoch = runtime_epoch + 1,
    runtime_owner = NULL,
    runtime_lease_until = NULL,
    runtime_status = 'offline',
    launch_after = NULL,
    wake_pending = false,
    state_revision = state_revision + 1,
    last_state_at = greatest(current_timestamp, world_anchor, settled_at, last_state_at),
    sleep_since = greatest(current_timestamp, world_anchor, settled_at, sleep_since),
    sleep_cycle = gen_random_uuid()::text,
    sleep_phase = 'forced_sleep',
    sleep_cause = 'manual',
    activity = CASE
        WHEN activity->>'status' = 'running' THEN jsonb_set(activity, '{status}', '"paused"')
        ELSE activity
    END;

UPDATE public.actor_grants SET scope_revision = scope_revision + 1;

UPDATE public.memory_behavior_sources SET enabled=false;

UPDATE public.memory_records
SET valid_until=greatest(valid_from,current_timestamp)
WHERE category='behavior' AND valid_until IS NULL AND deleted_at IS NULL;

UPDATE public.social_agenda
SET status = 'cancelled', reason = 'restored', changed_at = current_timestamp, revision = revision + 1
WHERE status IN ('waiting','deferred');

UPDATE public.project_reviews
SET status = 'cancelled', result = '{"reason":"restored"}'::jsonb
WHERE status = 'pending';

UPDATE public.channel_accounts
SET access_mode = 'closed', allow_proactive = false, revision = revision + 1;

UPDATE public.actor_grants g
SET conversation_ids = ARRAY[]::text[]
FROM public.channel_accounts a
WHERE a.character_id = g.character_id AND a.channel_id = g.channel_id
  AND a.connector_subject = g.subject_id;

UPDATE public.presentation_plugins
SET enabled = false, connection_revision = connection_revision + 1, changed_at = current_timestamp;

DELETE FROM public.console_sessions;

DELETE FROM public.scene_image_scans WHERE objects IS NULL;
UPDATE public.scene_imports SET recognition='failed' WHERE recognition='recognizing';

UPDATE public.console_channel_accounts SET enabled = false, revision = revision + 1;

UPDATE public.wake_alarms
SET status = 'cancelled', resolved_at = current_timestamp
WHERE status = 'armed';

UPDATE public.commands
SET status = 'failed', error = jsonb_build_object(
    'type', 'about:blank', 'title', 'Recovery boundary', 'status', 409,
    'code', 'restore_interrupted'
)
WHERE status IN ('queued', 'running');

UPDATE public.room_activities SET status = 'paused'
WHERE lane = 'primary' AND status = 'running';

DELETE FROM public.room_resource_claims claims USING public.room_activities activity
WHERE claims.character_id = activity.character_id AND claims.activity_id = activity.activity_id
  AND activity.lane = 'primary' AND activity.status = 'paused';

INSERT INTO public.delivery_channels (character_id, channel_id, enabled, generation)
SELECT character_id, channel_id, false, 1
FROM (
    SELECT character_id, channel_id FROM public.delivery_channels
    UNION SELECT character_id, channel_id FROM public.deliveries
    UNION SELECT character_id, channel_id FROM public.actor_grants WHERE channel_id IS NOT NULL
) AS known_channels
ON CONFLICT (character_id, channel_id) DO UPDATE SET
    enabled = false, generation = public.delivery_channels.generation + 1;

UPDATE public.deliveries
SET
    status = CASE WHEN status = 'submitted' THEN 'submitted' ELSE 'unknown' END,
    reconciliation_status = 'operator_review',
    active_lease_id = NULL,
    review_at = NULL,
    delivery_revision = delivery_revision + 1,
    updated_at = greatest(current_timestamp, updated_at)
WHERE status IN ('queued', 'leased', 'in_flight', 'submitted', 'failed', 'unknown');

UPDATE public.model_budget_requests SET status = 'cancelled' WHERE status = 'reserved';
UPDATE public.model_budget_requests SET status = 'unknown' WHERE status = 'started';

WITH restored AS (
    UPDATE public.character_streams SET high_water = high_water + 1
    RETURNING character_id, high_water
)
INSERT INTO public.events (
    character_id, sequence, event_id, type, source, occurred_at, recorded_at, data, state_revision
)
SELECT restored.character_id, restored.high_water, gen_random_uuid()::text,
    'runtime.restored', 'control', current_timestamp, current_timestamp,
    '{"isolation":"manual","outbound":"operator_review"}'::jsonb, state.state_revision
FROM restored JOIN public.characters state USING (character_id);
