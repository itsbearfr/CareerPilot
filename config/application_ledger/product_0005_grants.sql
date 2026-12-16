-- PREPARED ONLY. Separate production migration/permission approval is required.
DO $$ BEGIN
IF current_database() <> 'careerpilot_applications' OR
   (SELECT version_num FROM public.alembic_version) <> '0005' THEN
 RAISE EXCEPTION 'approved_product_target_and_revision_required';
END IF;
IF NOT (SELECT stopped FROM application_execution.control WHERE id='applications') THEN
 RAISE EXCEPTION 'persistent_STOP_required';
END IF;
END $$;
BEGIN;
REVOKE CREATE ON SCHEMA dashboard_local FROM PUBLIC;
GRANT USAGE ON SCHEMA dashboard_local TO careerpilot_applications_runtime;
GRANT SELECT, INSERT, UPDATE ON dashboard_local.planning_state,
 public.inference_records, public.jobs, public.discovery_runs
 TO careerpilot_applications_runtime;
GRANT USAGE, SELECT ON SEQUENCE public.jobs_id_seq TO careerpilot_applications_runtime;
GRANT SELECT, INSERT ON public.incoming_communications, public.communication_notifications
 TO careerpilot_applications_runtime;
-- Canonical application/history/outbox/budget rights are preserved from the approved base role.
-- No DELETE, owner, CREATE, migration, outgoing mail or STOP changes are granted here.
COMMIT;
