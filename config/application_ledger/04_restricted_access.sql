DO $$ BEGIN
IF current_database() <> 'careerpilot_applications' THEN
 RAISE EXCEPTION 'wrong_application_database';
END IF;
END $$;
-- Run as provisioning administrator only after explicit authorization.
REVOKE ALL ON DATABASE careerpilot_applications FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM careerpilot_applications_runtime;
GRANT CONNECT ON DATABASE careerpilot_applications TO careerpilot_applications_runtime;
GRANT USAGE ON SCHEMA public, application_execution TO careerpilot_applications_runtime;
GRANT SELECT, INSERT, UPDATE ON public.applications, public.application_attempts, public.queue_outbox, public.campaign_budgets, public.budget_bindings, public.budget_reservations TO careerpilot_applications_runtime;
GRANT SELECT, INSERT ON public.application_history, public.queue_inbox TO careerpilot_applications_runtime;
GRANT SELECT, UPDATE ON application_execution.control TO careerpilot_applications_runtime;
GRANT SELECT ON public.alembic_version, application_execution.alembic_version TO careerpilot_applications_runtime;
ALTER ROLE careerpilot_applications_runtime SET statement_timeout = '15s';
ALTER ROLE careerpilot_applications_runtime SET lock_timeout = '5s';
ALTER ROLE careerpilot_applications_runtime SET idle_in_transaction_session_timeout = '30s';
ALTER ROLE careerpilot_applications_runtime SET search_path = 'pg_catalog,public';
