"""Issue minimal care-lookup evidence bound to exact permitted wording and physical review."""
import json

from runtime.errors import BusinessError

from domain import care_rules, glossary, intakes, retrieval
from domain.contracts import digest, found, packed, reference, word


def record(conn, code):
    row = found(conn, "SELECT * FROM care_packets WHERE code=?", (code,),
                "Cleaning evidence packet does not exist", "packet_missing")
    row["packet"] = json.loads(row["packet"])
    return row


def selected_variant(conn, result, scope):
    selected = result["selected_term"]
    if not selected:
        raise BusinessError("Confirm an unambiguous reviewed term before building evidence", code="term_unset")
    hit = next((item for item in result["hits"] if item["term"] == selected), None)
    if not hit:
        raise BusinessError("Selected glossary term is absent from this result", code="term_unset")
    if glossary.active_version(conn, selected, scope) != hit["edition"]:
        raise BusinessError("The selected translation edition has changed", code="lookup_stale")
    edition = glossary.lookup_variant(conn, selected, scope, hit["edition"])
    published = found(
        conn, "SELECT review_ref FROM published_variants WHERE code=? AND jurisdiction=? AND "
        "source_language=? AND target_language=? AND edition=?",
        (selected, *scope, hit["edition"]), "The translation has no review reference", "review_missing",
    )
    return {**edition, **published, "action": hit["action"]}


def build_content(conn, selected, intake, scope, request):
    permitted = care_rules.inspect(conn, intake, selected["action"])
    witnesses = care_rules.quote_permission(permitted)
    return {
        "kind": "textile-care-lookup",
        "asset": {"code": intake["code"], "revision": intake["revision"], "fiber": intake["fiber"]},
        "locale": {"jurisdiction": scope[0], "source_language": scope[1], "target_language": scope[2]},
        "term": {"code": selected["code"], "edition": selected["edition"], "source_phrase": selected["phrase"],
                 "quoted_wording": selected["wording"], "action": selected["action"]},
        "evidence": {"official_reference": selected["source_ref"], "review_receipt": selected["review_ref"],
                     "intake_receipt": intake["intake_ref"], "witness_receipts": witnesses},
        "dispatch": {"requested_for": request},
    }


def issue(conn, body, _role):
    lookup = reference(body, "lookup")
    packet = reference(body, "packet")
    purpose = word(body, "requested_for", minimum=5, maximum=180)
    result, intake, scope = retrieval.fresh(conn, lookup)
    selected = selected_variant(conn, result, scope)
    body = build_content(conn, selected, intake, scope, purpose)
    checksum = digest(body)
    conn.execute(
        "INSERT INTO care_packets(code,lookup_code,accession,version_digest,packet,digest) VALUES (?,?,?,?,?,?)",
        (packet, lookup, intake["code"], result["version_digest"], packed(body), checksum),
    )
    return {"packet": packet, "status": "current", "digest": checksum, "content": body}


def validation(conn, row):
    body = row["packet"]
    if digest(body) != row["digest"]:
        raise BusinessError("Evidence packet fingerprint no longer matches", code="packet_integrity")
    try:
        result, intake, scope = retrieval.fresh(conn, row["lookup_code"])
    except BusinessError as error:
        if error.code != "lookup_stale":
            raise
        return {"status": "stale", "reason": "A care restriction, asset review or glossary translation changed"}
    if row["version_digest"] != result["version_digest"]:
        return {"status": "stale", "reason": "The packet no longer points to the lookup version"}
    term = selected_variant(conn, result, scope)
    care = care_rules.inspect(conn, intake, term["action"])
    if care["status"] != "supported":
        return {"status": "stale", "reason": "Current item-specific evidence excludes the quote"}
    return {"status": "current", "content": body}


def read(conn, body, role):
    code = reference(body, "packet")
    saved = record(conn, code)
    active = validation(conn, saved)
    result = {"packet": code, "digest": saved["digest"], **active}
    if active["status"] == "current" and role == "viewer":
        quoted = active["content"]
        result["content"] = {key: quoted[key] for key in ("kind", "asset", "locale", "term")}
    return result


def validate_batch(conn, body, _role):
    supplied = body.get("packets")
    if not isinstance(supplied, list) or not 1 <= len(supplied) <= 30:
        raise BusinessError("Provide one to thirty packet references", 422)
    canonical = list(dict.fromkeys(reference({"packet": item}, "packet") for item in supplied))
    checks = []
    for code in canonical:
        try:
            row = record(conn, code)
        except BusinessError as error:
            if error.code != "packet_missing":
                raise
            checks.append({"packet": code, "status": "missing"})
            continue
        result = validation(conn, row)
        checks.append({"packet": code, "digest": row["digest"], "status": result["status"]})
    return {"results": checks, "current": sum(check["status"] == "current" for check in checks)}


def for_accession(conn, body, role):
    code = reference(body, "accession")
    intakes.record(conn, code)
    rows = conn.execute("SELECT code,digest,version_digest FROM care_packets WHERE accession=? ORDER BY code", (code,))
    packets = []
    for raw in rows:
        entry = dict(raw)
        current = validation(conn, record(conn, entry["code"]))
        entry["status"] = current["status"]
        if role == "viewer":
            entry.pop("version_digest")
        packets.append(entry)
    return {"accession": code, "packets": packets}


def check_digest(conn, body, _role):
    code = reference(body, "packet")
    supplied = word(body, "digest", minimum=64, maximum=64)
    if any(character not in "abcdef0123456789" for character in supplied):
        raise BusinessError("Packet digest must be lowercase hexadecimal", 422)
    stored = record(conn, code)
    if stored["digest"] != supplied:
        return {"packet": code, "match": False, "status": "mismatch"}
    current = validation(conn, stored)
    return {"packet": code, "match": True, "status": current["status"]}


def summary(conn, body, _role):
    code = reference(body, "packet")
    item = record(conn, code)
    checked = validation(conn, item)
    return {"packet": code, "issued_at": item["recorded_at"], "status": checked["status"],
            "content_available": checked["status"] == "current", "sha256": item["digest"]}
