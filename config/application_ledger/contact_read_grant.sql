-- Prepared only; included in the consolidated existing-service resume request.
BEGIN;
DO $$ BEGIN
 IF current_database() <> 'careerpilot_applications' OR
    NOT (SELECT stopped FROM application_execution.control WHERE id='applications') THEN
   RAISE EXCEPTION 'exact_application_database_and_STOP_required';
 END IF;
END $$;
GRANT SELECT ON public.recruiter_contacts TO careerpilot_applications_runtime;
-- No INSERT/UPDATE/DELETE/schema/owner privilege. Import remains an explicit operator action.
COMMIT;
-- Rollback if needed: REVOKE SELECT ON public.recruiter_contacts FROM careerpilot_applications_runtime;
