"""Keep physical textile identity, layered construction and intake revision provenance."""
from runtime.errors import BusinessError

from domain.contracts import FIBERS, JURISDICTIONS, LANGUAGES, choice, found, integer, reference, word

CARE_STATES = {"review", "active", "quarantine"}
ZONES = {"face", "lining", "trim", "repair"}
TRANSITIONS = {
    "review": {"active", "quarantine"},
    "active": {"review", "quarantine"},
    "quarantine": {"review"},
}


def record(conn, code):
    return found(
        conn,
        "SELECT * FROM textile_accessions WHERE code=?",
        (code,),
        "Textile accession does not exist",
        "accession_missing",
    )


def register(conn, body, _role):
    accession = reference(body, "accession")
    title = word(body, "title", minimum=4, maximum=120)
    jurisdiction = choice(body, "jurisdiction", JURISDICTIONS)
    language = choice(body, "source_language", LANGUAGES)
    fiber = choice(body, "fiber", FIBERS)
    receipt = reference(body, "intake_ref")
    notes = word(body, "notes", minimum=5)
    conn.execute(
        "INSERT INTO textile_accessions VALUES (?,?,?,?,?,'review',1,?,?)",
        (accession, title, jurisdiction, language, fiber, receipt, notes),
    )
    event(conn, accession, 1, "intake_registered", receipt, notes)
    return record(conn, accession)


def event(conn, code, revision, key, evidence, note):
    conn.execute(
        "INSERT INTO accession_events VALUES (?,?,?,?,?)",
        (code, revision, key, evidence, note),
    )


def update_revision(conn, original, key, evidence, note):
    revision = original["revision"] + 1
    conn.execute("UPDATE textile_accessions SET revision=? WHERE code=?", (revision, original["code"]))
    event(conn, original["code"], revision, key, evidence, note)
    return revision


def check_revision(current, supplied):
    if current["revision"] != supplied:
        raise BusinessError("A newer physical intake observation exists", code="intake_stale")


def material_layers(conn, code):
    query = "SELECT * FROM textile_layers WHERE accession=? ORDER BY layer_ref"
    return [dict(row) for row in conn.execute(query, (code,))]


def add_layer(conn, body, _role):
    code = reference(body, "accession")
    current = record(conn, code)
    check_revision(current, integer(body, "expected_revision", 1, 1_000_000))
    if current["care_state"] == "quarantine":
        raise BusinessError("Return the accession to review before adding a physical layer", code="intake_quarantine")
    receipt = reference(body, "layer_ref")
    fiber = choice(body, "material", FIBERS - {"mixed"})
    part = choice(body, "affected_zone", ZONES)
    sensitive = body.get("dye_sensitive")
    if type(sensitive) is not bool:
        raise BusinessError("Layer dye sensitivity must be explicitly observed", 422)
    conn.execute(
        "INSERT INTO textile_layers VALUES (?,?,?,?,?)",
        (code, receipt, fiber, part, int(sensitive)),
    )
    if current["care_state"] == "active":
        conn.execute("UPDATE textile_accessions SET care_state='review' WHERE code=?", (code,))
    revision = update_revision(conn, current, "layer_observed", receipt, f"{part}:{fiber}")
    return {"accession": code, "layer_ref": receipt, "revision": revision, "care_state": record(conn, code)["care_state"]}


def change_state(conn, body, _role):
    code = reference(body, "accession")
    current = record(conn, code)
    check_revision(current, integer(body, "expected_revision", 1, 1_000_000))
    target = choice(body, "care_state", CARE_STATES)
    if target not in TRANSITIONS[current["care_state"]]:
        raise BusinessError("This intake state transition is not permitted", code="intake_transition")
    receipt = reference(body, "review_ref")
    reason = word(body, "reason", minimum=6)
    if target == "active":
        layers = material_layers(conn, code)
        if not any(item["affected_zone"] == "face" for item in layers):
            raise BusinessError("A confirmed face layer is required to activate lookup", code="face_missing")
        if current["fiber"] == "mixed" and len({item["material"] for item in layers}) < 2:
            raise BusinessError("A mixed accession needs two physically recorded materials", code="layers_incomplete")
    conn.execute("UPDATE textile_accessions SET care_state=? WHERE code=?", (target, code))
    update_revision(conn, current, "status:" + target, receipt, reason)
    return record(conn, code)


def linked_glossary_scope(intake, body):
    source = choice(body, "source_language", LANGUAGES)
    target = choice(body, "target_language", LANGUAGES)
    if source != intake["source_language"]:
        raise BusinessError("Requested source language differs from the actual intake label", code="source_locale")
    if source == target:
        raise BusinessError("Choose distinct source and target languages for translation lookup", 422)
    if "jurisdiction" in body and choice(body, "jurisdiction", JURISDICTIONS) != intake["jurisdiction"]:
        raise BusinessError("The requested guide jurisdiction differs from the intake record", code="jurisdiction")
    return intake["jurisdiction"], source, target


def detail(conn, body, role):
    code = reference(body, "accession")
    current = record(conn, code)
    visible = {"accession": code, "title": current["title"], "fiber": current["fiber"],
               "care_state": current["care_state"], "revision": current["revision"]}
    if role == "viewer":
        return visible
    revisions = conn.execute(
        "SELECT revision,event,evidence_ref,note FROM accession_events WHERE accession=? ORDER BY revision",
        (code,),
    )
    visible.update({"layers": material_layers(conn, code), "jurisdiction": current["jurisdiction"],
                    "source_language": current["source_language"], "notes": current["notes"],
                    "history": [dict(row) for row in revisions]})
    return visible


def correct_label_context(conn, body, _role):
    """Record a new physical label reading while returning the intake to review."""
    code = reference(body, "accession")
    original = record(conn, code)
    expected = integer(body, "expected_revision", 1, 1_000_000)
    check_revision(original, expected)
    if original["care_state"] == "quarantine":
        raise BusinessError("A quarantined label cannot be corrected before reassessment", code="intake_quarantine")
    jurisdiction = choice(body, "jurisdiction", JURISDICTIONS)
    language = choice(body, "source_language", LANGUAGES)
    if (jurisdiction, language) == (original["jurisdiction"], original["source_language"]):
        raise BusinessError("The label context is already identical", code="context_unchanged")
    slip = reference(body, "correction_ref")
    reason = word(body, "reason", minimum=6, maximum=200)
    conn.execute(
        "UPDATE textile_accessions SET jurisdiction=?, source_language=?,care_state='review' WHERE code=?",
        (jurisdiction, language, code),
    )
    revision = update_revision(conn, original, "label_context_revised", slip, reason)
    conn.execute("DELETE FROM lookup_cache WHERE accession=?", (code,))
    return {"accession": code, "source_language": language, "jurisdiction": jurisdiction,
            "revision": revision, "care_state": "review"}
