DO $$ BEGIN
IF current_database() <> 'careerpilot_applications' THEN
 RAISE EXCEPTION 'wrong_application_database';
END IF;
END $$;
BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE jobs (
    id SERIAL NOT NULL, 
    source VARCHAR(32) NOT NULL, 
    board VARCHAR(100) NOT NULL, 
    external_id VARCHAR(100) NOT NULL, 
    company VARCHAR(200) NOT NULL, 
    title VARCHAR(500) NOT NULL, 
    description TEXT, 
    location TEXT, 
    work_mode VARCHAR(32), 
    internship_duration TEXT, 
    application_deadline TIMESTAMP WITH TIME ZONE, 
    published_at TIMESTAMP WITH TIME ZONE, 
    application_url TEXT NOT NULL, 
    is_fixture BOOLEAN NOT NULL, 
    discovered_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_job_identity UNIQUE (source, board, external_id, is_fixture)
);

CREATE TABLE discovery_runs (
    id VARCHAR(36) NOT NULL, 
    source_id VARCHAR(64) NOT NULL, 
    mode VARCHAR(16) NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    finished_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    counts JSON NOT NULL, 
    error_code VARCHAR(64), 
    PRIMARY KEY (id)
);

CREATE INDEX ix_discovery_runs_source_id ON discovery_runs (source_id);

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

-- Running upgrade 0001 -> 0002

CREATE TABLE applications (
    id VARCHAR(36) NOT NULL, 
    candidate_ref VARCHAR(100) NOT NULL, 
    campaign_ref VARCHAR(100) NOT NULL, 
    job_key VARCHAR(200) NOT NULL, 
    company VARCHAR(200) NOT NULL, 
    title VARCHAR(500) NOT NULL, 
    application_url TEXT NOT NULL, 
    url_hash VARCHAR(64) NOT NULL, 
    mode VARCHAR(16) NOT NULL, 
    owner VARCHAR(16) NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    version INTEGER NOT NULL, 
    package JSON, 
    approved_hash VARCHAR(64), 
    blockers JSON NOT NULL, 
    next_action VARCHAR(100) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    submitted_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_application_sandbox CHECK (mode = 'sandbox'), 
    CONSTRAINT ck_application_owner CHECK (owner IN ('bear','careerpilot','manual')), 
    CONSTRAINT ck_application_status CHECK (status IN ('discovered','evaluating','eligible','ineligible','needs_information','prepared','approved','processing','submitted','blocked','failed','needs_verification','assessment','interview','rejected','offer','closed')), 
    CONSTRAINT ck_application_version CHECK (version > 0), 
    CONSTRAINT uq_application_job UNIQUE (candidate_ref, job_key), 
    CONSTRAINT uq_application_url UNIQUE (candidate_ref, url_hash)
);

CREATE TABLE queue_inbox (
    event_id VARCHAR(100) NOT NULL, 
    fingerprint VARCHAR(64) NOT NULL, 
    outcome VARCHAR(32) NOT NULL, 
    error_code VARCHAR(100), 
    received_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (event_id)
);

CREATE TABLE application_attempts (
    id VARCHAR(36) NOT NULL, 
    application_id VARCHAR(36) NOT NULL, 
    owner VARCHAR(16) NOT NULL, 
    package_hash VARCHAR(64) NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    claimed_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    lease_until TIMESTAMP WITH TIME ZONE NOT NULL, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    error_code VARCHAR(100), 
    evidence JSON, 
    PRIMARY KEY (id), 
    FOREIGN KEY(application_id) REFERENCES applications (id)
);

CREATE INDEX ix_application_attempts_application_id ON application_attempts (application_id);

CREATE UNIQUE INDEX uq_unresolved_attempt ON application_attempts (application_id) WHERE status IN ('processing','uncertain');

CREATE TABLE application_history (
    event_id VARCHAR(100) NOT NULL, 
    application_id VARCHAR(36) NOT NULL, 
    fingerprint VARCHAR(64) NOT NULL, 
    actor VARCHAR(16) NOT NULL, 
    action VARCHAR(32) NOT NULL, 
    from_status VARCHAR(32), 
    to_status VARCHAR(32) NOT NULL, 
    version INTEGER NOT NULL, 
    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    result JSON NOT NULL, 
    PRIMARY KEY (event_id), 
    FOREIGN KEY(application_id) REFERENCES applications (id)
);

CREATE INDEX ix_application_history_application_id ON application_history (application_id);

CREATE TABLE queue_outbox (
    id VARCHAR(100) NOT NULL, 
    application_id VARCHAR(36) NOT NULL, 
    version INTEGER NOT NULL, 
    payload JSON NOT NULL, 
    delivered BOOLEAN NOT NULL, 
    attempts INTEGER NOT NULL, 
    error_code VARCHAR(100), 
    PRIMARY KEY (id), 
    FOREIGN KEY(application_id) REFERENCES applications (id)
);

CREATE INDEX ix_queue_outbox_application_id ON queue_outbox (application_id);

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';

-- Running upgrade 0002 -> 0003

CREATE TABLE communication_bindings (
    id VARCHAR(36) NOT NULL, 
    account VARCHAR(320) NOT NULL, 
    thread_id VARCHAR(200) NOT NULL, 
    sender VARCHAR(320) NOT NULL, 
    application_id VARCHAR(36) NOT NULL, 
    authorization_ref VARCHAR(100) NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_communication_binding UNIQUE (account, thread_id)
);

CREATE TABLE communication_notifications (
    id VARCHAR(200) NOT NULL, 
    payload JSON NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    receipt JSON, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id)
);

CREATE TABLE outreach_campaigns (
    id VARCHAR(100) NOT NULL, 
    policy JSON NOT NULL, 
    PRIMARY KEY (id)
);

CREATE TABLE recruiter_contacts (
    id VARCHAR(36) NOT NULL, 
    email VARCHAR(320) NOT NULL, 
    company_key VARCHAR(100) NOT NULL, 
    details JSON NOT NULL, 
    verified BOOLEAN NOT NULL, 
    opted_out BOOLEAN NOT NULL, 
    discovered_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (email)
);

CREATE TABLE outreach (
    id VARCHAR(36) NOT NULL, 
    campaign_id VARCHAR(100) NOT NULL, 
    candidate_ref VARCHAR(100) NOT NULL, 
    contact_id VARCHAR(36) NOT NULL, 
    company_key VARCHAR(100) NOT NULL, 
    owner VARCHAR(16) NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    version INTEGER NOT NULL, 
    content JSON, 
    approved_hash VARCHAR(64), 
    draft_id VARCHAR(200), 
    message_id VARCHAR(200), 
    thread_id VARCHAR(200), 
    blocker VARCHAR(100), 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_outreach_owner CHECK (owner IN ('bear','careerpilot','manual')), 
    CONSTRAINT ck_outreach_status CHECK (status IN ('contact_discovered','contact_verified','draft_prepared','approved','sending','sent','delivery_failed','needs_verification','replied','opted_out','closed')), 
    FOREIGN KEY(campaign_id) REFERENCES outreach_campaigns (id), 
    FOREIGN KEY(contact_id) REFERENCES recruiter_contacts (id), 
    CONSTRAINT uq_outreach_company UNIQUE (candidate_ref, company_key), 
    CONSTRAINT uq_outreach_recipient UNIQUE (candidate_ref, contact_id)
);

CREATE TABLE communication_events (
    id VARCHAR(100) NOT NULL, 
    outreach_id VARCHAR(36) NOT NULL, 
    fingerprint VARCHAR(64) NOT NULL, 
    details JSON NOT NULL, 
    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(outreach_id) REFERENCES outreach (id)
);

CREATE INDEX ix_communication_events_outreach_id ON communication_events (outreach_id);

CREATE TABLE communication_outbox (
    id VARCHAR(100) NOT NULL, 
    outreach_id VARCHAR(36) NOT NULL, 
    kind VARCHAR(16) NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    account VARCHAR(320) NOT NULL, 
    recipient VARCHAR(320) NOT NULL, 
    local_day VARCHAR(10) NOT NULL, 
    payload JSON NOT NULL, 
    receipt JSON, 
    error VARCHAR(100), 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    dispatched_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    FOREIGN KEY(outreach_id) REFERENCES outreach (id)
);

CREATE INDEX ix_communication_outbox_outreach_id ON communication_outbox (outreach_id);

CREATE UNIQUE INDEX uq_account_recipient_send ON communication_outbox (account, recipient) WHERE kind = 'send';

CREATE TABLE incoming_communications (
    id VARCHAR(36) NOT NULL, 
    account VARCHAR(320) NOT NULL, 
    message_id VARCHAR(200) NOT NULL, 
    thread_id VARCHAR(200) NOT NULL, 
    outreach_id VARCHAR(36), 
    application_id VARCHAR(36), 
    classification JSON NOT NULL, 
    original JSON NOT NULL, 
    received_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(outreach_id) REFERENCES outreach (id), 
    CONSTRAINT uq_incoming_message UNIQUE (account, message_id)
);

UPDATE alembic_version SET version_num='0003' WHERE alembic_version.version_num = '0002';

-- Running upgrade 0003 -> 0004

CREATE TABLE campaign_budgets (
    id VARCHAR(100) NOT NULL, 
    version INTEGER NOT NULL, 
    config JSON NOT NULL, 
    history JSON NOT NULL, 
    PRIMARY KEY (id)
);

CREATE TABLE budget_bindings (
    campaign_ref VARCHAR(100) NOT NULL, 
    budget_id VARCHAR(100) NOT NULL, 
    PRIMARY KEY (campaign_ref), 
    FOREIGN KEY(budget_id) REFERENCES campaign_budgets (id)
);

CREATE TABLE budget_reservations (
    id VARCHAR(36) NOT NULL, 
    budget_id VARCHAR(100) NOT NULL, 
    kind VARCHAR(32) NOT NULL, 
    work_key VARCHAR(200) NOT NULL, 
    owner VARCHAR(16) NOT NULL, 
    local_day VARCHAR(10) NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    resolved_day VARCHAR(10), 
    history JSON NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_budget_work UNIQUE (budget_id, kind, work_key), 
    CONSTRAINT ck_budget_owner CHECK (owner IN ('bear','careerpilot','manual')), 
    CONSTRAINT ck_budget_status CHECK (status IN ('pending','uncertain','confirmed','failed','released')), 
    FOREIGN KEY(budget_id) REFERENCES campaign_budgets (id)
);

UPDATE alembic_version SET version_num='0004' WHERE alembic_version.version_num = '0003';

COMMIT;

