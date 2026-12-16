-- INERT REVIEW BUNDLE. Target must be absent; approval required.
-- Supply runtime authentication privately via Windows Credential Manager; never inline secrets.
CREATE ROLE careerpilot_applications_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE ROLE careerpilot_applications_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE DATABASE careerpilot_applications OWNER careerpilot_applications_owner;
REVOKE ALL ON DATABASE careerpilot_applications FROM PUBLIC;
-- Connect ONLY to careerpilot_applications as administrator, SET ROLE careerpilot_applications_owner, then files 02 and 03.
