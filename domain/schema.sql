CREATE TABLE textile_accessions(
    code TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    jurisdiction TEXT NOT NULL,
    source_language TEXT NOT NULL,
    fiber TEXT NOT NULL,
    care_state TEXT NOT NULL CHECK(care_state IN ('review','active','quarantine')),
    revision INTEGER NOT NULL CHECK(revision>0),
    intake_ref TEXT NOT NULL UNIQUE,
    notes TEXT NOT NULL
);
CREATE TABLE textile_layers(
    accession TEXT NOT NULL REFERENCES textile_accessions(code),
    layer_ref TEXT NOT NULL,
    material TEXT NOT NULL,
    affected_zone TEXT NOT NULL,
    dye_sensitive INTEGER NOT NULL CHECK(dye_sensitive IN (0,1)),
    PRIMARY KEY(accession,layer_ref)
);
CREATE TABLE accession_events(
    accession TEXT NOT NULL REFERENCES textile_accessions(code),
    revision INTEGER NOT NULL,
    event TEXT NOT NULL,
    evidence_ref TEXT NOT NULL,
    note TEXT NOT NULL,
    PRIMARY KEY(accession,revision)
);
CREATE TABLE glossary_terms(
    code TEXT PRIMARY KEY,
    action TEXT NOT NULL,
    label_mark TEXT NOT NULL
);
CREATE TABLE glossary_variants(
    code TEXT NOT NULL REFERENCES glossary_terms(code),
    jurisdiction TEXT NOT NULL,
    source_language TEXT NOT NULL,
    target_language TEXT NOT NULL,
    edition INTEGER NOT NULL CHECK(edition>0),
    phrase TEXT NOT NULL,
    wording TEXT NOT NULL,
    aliases TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    notes TEXT NOT NULL,
    PRIMARY KEY(code,jurisdiction,source_language,target_language,edition)
);
CREATE TABLE published_variants(
    code TEXT NOT NULL,
    jurisdiction TEXT NOT NULL,
    source_language TEXT NOT NULL,
    target_language TEXT NOT NULL,
    edition INTEGER NOT NULL,
    review_ref TEXT NOT NULL UNIQUE,
    publication_seq INTEGER PRIMARY KEY AUTOINCREMENT,
    FOREIGN KEY(code,jurisdiction,source_language,target_language,edition)
    REFERENCES glossary_variants(code,jurisdiction,source_language,target_language,edition)
);
CREATE TABLE care_constraints(
    accession TEXT NOT NULL REFERENCES textile_accessions(code),
    code TEXT NOT NULL,
    action TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('deny','witness')),
    reason TEXT NOT NULL,
    evidence_ref TEXT NOT NULL,
    active INTEGER NOT NULL CHECK(active IN (0,1)),
    PRIMARY KEY(accession,code)
);
CREATE TABLE care_witnesses(
    accession TEXT NOT NULL,
    constraint_code TEXT NOT NULL,
    receipt TEXT NOT NULL UNIQUE,
    accession_revision INTEGER NOT NULL,
    decision TEXT NOT NULL CHECK(decision IN ('supported','rejected')),
    note TEXT NOT NULL,
    PRIMARY KEY(accession,constraint_code,accession_revision),
    FOREIGN KEY(accession,constraint_code) REFERENCES care_constraints(accession,code)
);
CREATE TABLE lookup_cache(
    cache_key TEXT PRIMARY KEY,
    accession TEXT NOT NULL REFERENCES textile_accessions(code),
    query TEXT NOT NULL,
    found TEXT NOT NULL,
    version_digest TEXT NOT NULL
);
CREATE TABLE lookup_sessions(
    code TEXT PRIMARY KEY,
    accession TEXT NOT NULL REFERENCES textile_accessions(code),
    query TEXT NOT NULL,
    source_language TEXT NOT NULL,
    target_language TEXT NOT NULL,
    version_digest TEXT NOT NULL,
    hits TEXT NOT NULL,
    selected_term TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE care_packets(
    code TEXT PRIMARY KEY,
    lookup_code TEXT NOT NULL UNIQUE REFERENCES lookup_sessions(code),
    accession TEXT NOT NULL REFERENCES textile_accessions(code),
    version_digest TEXT NOT NULL,
    packet TEXT NOT NULL,
    digest TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
