-- PostgreSQL / SQLite relational schema reference for Nector AI Asset Health Prediction
-- Tables are also managed automatically by SQLAlchemy ORM in backend/app/models/entities.py.

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    role VARCHAR(40) NOT NULL DEFAULT 'technician',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS assets (
    id VARCHAR(32) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    asset_type VARCHAR(32) NOT NULL,
    location VARCHAR(160) NOT NULL,
    make VARCHAR(80) NOT NULL,
    model VARCHAR(80) NOT NULL,
    install_date DATE,
    capacity VARCHAR(64) NOT NULL DEFAULT 'N/A',
    status VARCHAR(32) NOT NULL DEFAULT 'operational',
    last_seen_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    id SERIAL PRIMARY KEY,
    asset_id VARCHAR(32) NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    timestamp TIMESTAMPTZ NOT NULL,
    metrics JSONB NOT NULL,
    data_issue VARCHAR(24) NOT NULL DEFAULT 'none',
    validation_notes JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_readings_asset_ts ON sensor_readings(asset_id, timestamp);

CREATE TABLE IF NOT EXISTS predictions (
    id SERIAL PRIMARY KEY,
    reading_id INTEGER NOT NULL UNIQUE REFERENCES sensor_readings(id) ON DELETE CASCADE,
    asset_id VARCHAR(32) NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    timestamp TIMESTAMPTZ NOT NULL,
    health_score DOUBLE PRECISION NOT NULL,
    health_band VARCHAR(16) NOT NULL,
    failure_probability DOUBLE PRECISION NOT NULL,
    rul_hours INTEGER NOT NULL,
    predicted_fault VARCHAR(64) NOT NULL,
    fault_confidence DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    explanation JSONB NOT NULL DEFAULT '[]'::jsonb,
    recommendation TEXT NOT NULL DEFAULT '',
    recommendation_source VARCHAR(24) NOT NULL DEFAULT 'fallback',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_predictions_asset_ts ON predictions(asset_id, timestamp);

CREATE TABLE IF NOT EXISTS alerts (
    id SERIAL PRIMARY KEY,
    asset_id VARCHAR(32) NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    issue_key VARCHAR(80) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'open',
    occurrence_count INTEGER NOT NULL DEFAULT 1,
    first_seen_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL,
    latest_health_score DOUBLE PRECISION NOT NULL,
    message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_alerts_asset_issue_status ON alerts(asset_id, issue_key, status);

CREATE TABLE IF NOT EXISTS work_orders (
    id SERIAL PRIMARY KEY,
    asset_id VARCHAR(32) NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    alert_id INTEGER REFERENCES alerts(id) ON DELETE SET NULL,
    assigned_to_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    title VARCHAR(180) NOT NULL,
    description TEXT NOT NULL,
    priority VARCHAR(20) NOT NULL DEFAULT 'medium',
    status VARCHAR(24) NOT NULL DEFAULT 'open',
    work_done TEXT,
    resolution_notes TEXT,
    manager_acknowledged BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS maintenance_history (
    id SERIAL PRIMARY KEY,
    asset_id VARCHAR(32) NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    work_order_id INTEGER REFERENCES work_orders(id) ON DELETE SET NULL,
    date TIMESTAMPTZ NOT NULL,
    maintenance_type VARCHAR(32) NOT NULL DEFAULT 'corrective',
    issue VARCHAR(120) NOT NULL,
    action TEXT NOT NULL,
    performed_by VARCHAR(120)
);
