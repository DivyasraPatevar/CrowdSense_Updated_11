CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL COLLATE NOCASE,
    password_hash TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS locations (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);

CREATE TABLE IF NOT EXISTS zones (
    id INTEGER PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    popularity REAL NOT NULL DEFAULT 1.0,
    UNIQUE (location_id, name));

-- Crowd statistics only. No images, faces or identities are ever stored.
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL,
    location TEXT NOT NULL,
    zone TEXT NOT NULL,
    zone_id INTEGER NOT NULL REFERENCES zones(id) ON DELETE CASCADE,
    crowd_count INTEGER NOT NULL,
    capacity INTEGER NOT NULL,
    status TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('sample','simulated','video','webcam')));
CREATE INDEX IF NOT EXISTS idx_readings ON readings (zone_id, mode, timestamp);
CREATE INDEX IF NOT EXISTS idx_readings_ts ON readings (timestamp);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, resolved_at TEXT,
    location TEXT NOT NULL, zone TEXT NOT NULL,
    zone_id INTEGER NOT NULL REFERENCES zones(id) ON DELETE CASCADE,
    type TEXT NOT NULL, severity TEXT NOT NULL,
    crowd_count INTEGER NOT NULL, capacity INTEGER NOT NULL,
    description TEXT NOT NULL,
    dataset TEXT NOT NULL CHECK (dataset IN ('demo','ai')),
    acknowledged INTEGER NOT NULL DEFAULT 0);

CREATE TABLE IF NOT EXISTS recommendations (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT,
    location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
    zone_id INTEGER REFERENCES zones(id) ON DELETE CASCADE,
    audience TEXT NOT NULL CHECK (audience IN ('public','admin')),
    dataset TEXT NOT NULL CHECK (dataset IN ('demo','ai')),
    condition_key TEXT NOT NULL,
    title TEXT NOT NULL,
    priority TEXT NOT NULL CHECK (priority IN ('High','Medium','Low')),
    affected_zone TEXT NOT NULL,
    explanation TEXT NOT NULL,
    suggested_action TEXT NOT NULL,
    alternative TEXT,
    alternative_status TEXT,
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending','In Progress','Completed')),
    source TEXT NOT NULL DEFAULT 'Decision support'
);
CREATE INDEX IF NOT EXISTS idx_recommendations_active
    ON recommendations(location_id, audience, dataset, resolved_at);

CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('video','webcam')),
    location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
    path TEXT, device_index INTEGER,
    regions TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value REAL NOT NULL);
