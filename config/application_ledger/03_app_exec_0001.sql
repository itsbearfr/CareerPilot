DO $$ BEGIN
IF current_database() <> 'careerpilot_applications' THEN
 RAISE EXCEPTION 'wrong_application_database';
END IF;
END $$;
BEGIN;
SELECT pg_advisory_xact_lock(hashtextextended('application_execution_migration',0));
CREATE SCHEMA application_execution;
CREATE TABLE application_execution.alembic_version(version_num varchar(32) PRIMARY KEY);
CREATE TABLE application_execution.control (
 id varchar(32) PRIMARY KEY CHECK (id='applications'),
 stopped boolean NOT NULL DEFAULT true,
 generation integer NOT NULL DEFAULT 1,
 legacy_outstanding integer CHECK (legacy_outstanding >= 0),
 legacy_contained boolean NOT NULL DEFAULT false,
 history jsonb NOT NULL DEFAULT '[]'::jsonb
);
ALTER TABLE public.applications ADD CONSTRAINT application_owner_careerpilot
 CHECK (owner = 'careerpilot');
ALTER TABLE public.application_attempts ADD CONSTRAINT attempt_owner_careerpilot
 CHECK (owner = 'careerpilot');
INSERT INTO application_execution.control(id) VALUES ('applications');
INSERT INTO application_execution.alembic_version VALUES ('app_exec_0001');
COMMIT;
