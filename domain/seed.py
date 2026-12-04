"""Seed original sample label vocabulary and a small synthetic intake."""
from domain import care_rules, labels, packets, retrieval
from domain.contracts import packed

SCOPE = {"jurisdiction": "harbor", "source_language": "zh", "target_language": "en"}
ACCESSION = "TEXTILE-HARBOR"
VARIANTS = (
    ("TERM-AIR", "air", "dashed-loop", "阴处通风", "Air the fabric in shade", ["通风", "shade air"], "GUIDE-AIR", "REVIEW-AIR"),
    ("TERM-RINSE", "rinse", "water-ring", "漂洗", "Rinse as specified by the archive guide", ["过水", "rinse"], "GUIDE-RINSE", "REVIEW-RINSE"),
    ("TERM-BRUSH", "brush", "short-comb", "软刷除尘", "Brush loose dust lightly", ["刷尘", "soft brush"], "GUIDE-BRUSH", "REVIEW-BRUSH"),
    ("TERM-PRESS", "press", "weight-triangle", "压平", "Press with the specified barrier", ["熨平", "press"], "GUIDE-PRESS", "REVIEW-PRESS"),
)


def seed(conn):
    conn.execute(
        "INSERT OR IGNORE INTO textile_accessions VALUES "
        "('TEXTILE-HARBOR','海口旧布料留样','harbor','zh','linen','active',2,'INTAKE-HARBOR','合成旧布修护留样')"
    )
    conn.execute(
        "INSERT OR IGNORE INTO textile_layers VALUES ('TEXTILE-HARBOR','LAYER-FACE','linen','face',0)"
    )
    conn.execute(
        "INSERT OR IGNORE INTO accession_events VALUES "
        "('TEXTILE-HARBOR',1,'intake_registered','INTAKE-HARBOR','原件接收'),"
        "('TEXTILE-HARBOR',2,'status:active','REVIEW-ASSET','实物复核通过')"
    )
    conn.execute(
        "INSERT OR IGNORE INTO care_constraints VALUES "
        "('TEXTILE-HARBOR','CARE-RINSE','rinse','deny','渐变染边未允许接触水','NOTE-FIBER',1)"
    )
    for code, action, mark, phrase, wording, aliases, source, review in VARIANTS:
        conn.execute("INSERT OR IGNORE INTO glossary_terms VALUES (?,?,?)", (code, action, mark))
        conn.execute(
            "INSERT OR IGNORE INTO glossary_variants VALUES (?, 'harbor','zh','en',1,?,?,?,?,?)",
            (code, phrase, wording, packed(aliases), source, "Synthetic museum glossary"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO published_variants(code,jurisdiction,source_language,target_language,edition,review_ref) "
            "VALUES (?, 'harbor','zh','en',1,?)", (code, review),
        )
    conn.execute(
        "INSERT OR IGNORE INTO glossary_variants VALUES "
        "('TERM-AIR','inland','zh','en',1,'阴处通风','Leave near an indoor open shelf','[]','GUIDE-INLAND','另一个地域稿')"
    )
    conn.execute(
        "INSERT OR IGNORE INTO published_variants(code,jurisdiction,source_language,target_language,edition,review_ref) "
        "VALUES ('TERM-AIR','inland','zh','en',1,'REVIEW-INLAND')"
    )


def demo(conn):
    query = retrieval.search(
        conn, {"accession": ACCESSION, "lookup": "DEMO-AIR-QUERY", "query": "阴处通风", **SCOPE}, "operator",
    )
    evidence = packets.issue(
        conn, {"lookup": query["lookup"], "packet": "DEMO-AIR-EVIDENCE", "requested_for": "布料护理桌查阅"}, "admin",
    )
    plan = labels.register(
        conn, {"label": "DEMO-LABEL", "accession": ACCESSION, "target_language": "en", "shards": [1, 2]}, "operator",
    )
    pending = labels.lookup(
        conn, {"label": "DEMO-LABEL", "result": "DEMO-LABEL-PENDING", "expected_revision": 1}, "operator",
    )
    labels.transcribe(
        conn, {"label": "DEMO-LABEL", "shard_no": 2, "version": 1, "text": "shade air", "source_ref": "DEMO-SLIP-2"},
        "operator",
    )
    labels.transcribe(
        conn, {"label": "DEMO-LABEL", "shard_no": 1, "version": 1, "text": "阴处通风", "source_ref": "DEMO-SLIP-1"},
        "operator",
    )
    combined = labels.lookup(
        conn, {"label": "DEMO-LABEL", "result": "DEMO-LABEL-COMBINED", "expected_revision": 3}, "operator",
    )
    return {"lookup": query, "evidence": evidence, "label_plan": plan,
            "label_before_collection": pending, "label_combined": combined,
            "separate_item_condition": care_rules.review(conn, {"accession": ACCESSION, "action": "rinse"}, "admin")}
