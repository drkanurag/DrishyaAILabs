-- Drishya Plant Intelligence - Initial Relational Schema (PostgreSQL 15+)
-- Optional TimescaleDB: SELECT create_hypertable('alarm_events', 'occurred_at', if_not_exists => TRUE);

CREATE TABLE IF NOT EXISTS sites (
    site_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    region TEXT,
    timezone TEXT NOT NULL DEFAULT 'UTC',
    environment TEXT NOT NULL DEFAULT 'SIMULATION',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS process_units (
    unit_id TEXT PRIMARY KEY,
    site_id TEXT NOT NULL REFERENCES sites(site_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    console_id TEXT NOT NULL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS assets (
    asset_id TEXT PRIMARY KEY,
    site_id TEXT NOT NULL REFERENCES sites(site_id) ON DELETE CASCADE,
    unit_id TEXT REFERENCES process_units(unit_id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    asset_type TEXT NOT NULL,
    criticality TEXT NOT NULL DEFAULT 'STANDARD',
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS asset_relationships (
    relationship_id TEXT PRIMARY KEY,
    site_id TEXT NOT NULL REFERENCES sites(site_id) ON DELETE CASCADE,
    source_asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    target_asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    relationship_type TEXT NOT NULL,
    direction TEXT NOT NULL DEFAULT 'DOWNSTREAM',
    provenance TEXT NOT NULL DEFAULT 'AUTHORIZED_REGISTRY'
);

CREATE TABLE IF NOT EXISTS alarm_tags (
    tag_name TEXT PRIMARY KEY,
    site_id TEXT NOT NULL REFERENCES sites(site_id) ON DELETE CASCADE,
    asset_id TEXT REFERENCES assets(asset_id) ON DELETE SET NULL,
    console_id TEXT,
    alarm_type TEXT NOT NULL,
    default_priority TEXT NOT NULL DEFAULT 'MEDIUM',
    description TEXT,
    sop_reference TEXT
);

CREATE TABLE IF NOT EXISTS alarm_events (
    event_id UUID PRIMARY KEY,
    source_event_id TEXT NOT NULL,
    site_id TEXT NOT NULL REFERENCES sites(site_id) ON DELETE CASCADE,
    asset_id TEXT,
    console_id TEXT,
    tag_name TEXT NOT NULL,
    alarm_type TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('ACTIVE', 'CLEARED', 'ACKNOWLEDGED')),
    priority TEXT,
    message TEXT,
    acknowledged_by TEXT,
    acknowledged_at TIMESTAMPTZ,
    occurred_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    provenance TEXT NOT NULL DEFAULT 'SIMULATION',
    raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE(site_id, source_event_id)
);

CREATE INDEX IF NOT EXISTS idx_alarm_events_time ON alarm_events(site_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_alarm_events_tag_time ON alarm_events(site_id, tag_name, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_alarm_events_asset_time ON alarm_events(site_id, asset_id, occurred_at DESC);

CREATE TABLE IF NOT EXISTS quarantined_events (
    quarantine_id UUID PRIMARY KEY,
    site_id TEXT,
    reason TEXT NOT NULL,
    raw_payload JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS incidents (
    incident_id UUID PRIMARY KEY,
    site_id TEXT NOT NULL REFERENCES sites(site_id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    summary TEXT,
    severity TEXT NOT NULL DEFAULT 'MEDIUM',
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'INVESTIGATING', 'MITIGATED', 'CLOSED')),
    asset_id TEXT,
    assigned_to TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS incident_events (
    incident_id UUID NOT NULL REFERENCES incidents(incident_id) ON DELETE CASCADE,
    event_id UUID NOT NULL REFERENCES alarm_events(event_id) ON DELETE CASCADE,
    PRIMARY KEY (incident_id, event_id)
);

CREATE TABLE IF NOT EXISTS operator_feedback (
    feedback_id UUID PRIMARY KEY,
    site_id TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    feedback_category TEXT NOT NULL CHECK (
        feedback_category IN (
            'PREDICTION_CORRECT',
            'PREDICTION_INCORRECT',
            'FALSE_ALERT',
            'USEFUL_RECOMMENDATION',
            'IRRELEVANT_RECOMMENDATION',
            'MISSING_CONTEXT'
        )
    ),
    notes TEXT,
    verified_outcome BOOLEAN NOT NULL DEFAULT FALSE,
    submitted_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS investigations (
    investigation_id UUID PRIMARY KEY,
    site_id TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    citations JSONB NOT NULL DEFAULT '[]'::jsonb,
    confidence TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS shift_reports (
    report_id UUID PRIMARY KEY,
    site_id TEXT NOT NULL,
    shift_name TEXT NOT NULL,
    period_start TIMESTAMPTZ NOT NULL,
    period_end TIMESTAMPTZ NOT NULL,
    summary JSONB NOT NULL,
    generated_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS rationalization_requests (
    request_id UUID PRIMARY KEY,
    site_id TEXT NOT NULL,
    tag_name TEXT NOT NULL,
    current_priority TEXT NOT NULL,
    proposed_priority TEXT NOT NULL,
    justification TEXT NOT NULL,
    impact_analysis TEXT,
    engineer TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING_REVIEW' CHECK (
        status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'IMPLEMENTED_MANUALLY')
    ),
    revision_history JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS roles (
    role_name TEXT PRIMARY KEY,
    permissions JSONB NOT NULL DEFAULT '[]'::jsonb
);

CREATE TABLE IF NOT EXISTS users (
    user_id UUID PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    role_name TEXT NOT NULL REFERENCES roles(role_name),
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_logs (
    audit_id UUID PRIMARY KEY,
    actor TEXT NOT NULL,
    role_name TEXT NOT NULL,
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS model_registry (
    model_name TEXT NOT NULL,
    model_version TEXT NOT NULL,
    algorithm TEXT NOT NULL,
    artifact_path TEXT NOT NULL,
    training_dataset TEXT NOT NULL,
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    deployment_status TEXT NOT NULL,
    registered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (model_name, model_version)
);
