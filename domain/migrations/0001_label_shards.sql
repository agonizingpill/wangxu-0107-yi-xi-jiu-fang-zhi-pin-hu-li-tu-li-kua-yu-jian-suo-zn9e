CREATE TABLE IF NOT EXISTS label_plans(
    code TEXT PRIMARY KEY,
    accession TEXT NOT NULL REFERENCES textile_accessions(code),
    jurisdiction TEXT NOT NULL,
    source_language TEXT NOT NULL,
    target_language TEXT NOT NULL,
    planned_shards TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK(revision>0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS label_shard_versions(
    label TEXT NOT NULL REFERENCES label_plans(code),
    shard_no INTEGER NOT NULL CHECK(shard_no>0),
    version INTEGER NOT NULL CHECK(version>0),
    text TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    accepted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(label,shard_no,version)
);
CREATE TABLE IF NOT EXISTS label_results(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL REFERENCES label_plans(code),
    plan_revision INTEGER NOT NULL,
    version_digest TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','recommended','manual_review','superseded')),
    term_code TEXT,
    payload TEXT NOT NULL,
    reason TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS label_results_label ON label_results(label);
