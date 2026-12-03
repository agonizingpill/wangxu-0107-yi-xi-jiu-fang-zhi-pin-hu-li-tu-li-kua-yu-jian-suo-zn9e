"""Resolve intake restrictions and versioned evidence for one conservation action."""
from runtime.errors import BusinessError

from domain import intakes
from domain.contracts import ACTIONS, choice, found, integer, reference, word

KINDS = {"deny", "witness"}
DECISIONS = {"supported", "rejected"}


def constraint(conn, code, item):
    return found(
        conn, "SELECT * FROM care_constraints WHERE accession=? AND code=?",
        (code, item), "Care condition not found on this accession", "constraint_missing",
    )


def change_body(conn, body):
    code = reference(body, "accession")
    current = intakes.record(conn, code)
    expected = integer(body, "expected_revision", 1, 1_000_000)
    intakes.check_revision(current, expected)
    return current


def put(conn, body, _role):
    accession = change_body(conn, body)
    code = accession["code"]
    item = reference(body, "constraint")
    action = choice(body, "action", ACTIONS | {"any"})
    kind = choice(body, "kind", KINDS)
    reason = word(body, "reason", minimum=5, maximum=230)
    receipt = reference(body, "evidence_ref")
    conn.execute(
        "INSERT INTO care_constraints VALUES (?,?,?,?,?,?,1)",
        (code, item, action, kind, reason, receipt),
    )
    revision = intakes.update_revision(conn, accession, "constraint_added", receipt, f"{kind}:{action}")
    conn.execute("DELETE FROM lookup_cache WHERE accession=?", (code,))
    return {**constraint(conn, code, item), "revision": revision}


def remove(conn, body, _role):
    accession = change_body(conn, body)
    code = accession["code"]
    item = reference(body, "constraint")
    current = constraint(conn, code, item)
    if not current["active"]:
        raise BusinessError("This condition has already been retired", code="constraint_retired")
    receipt = reference(body, "evidence_ref")
    note = word(body, "note", minimum=5, maximum=180)
    conn.execute("UPDATE care_constraints SET active=0 WHERE accession=? AND code=?", (code, item))
    revision = intakes.update_revision(conn, accession, "constraint_removed", receipt, note)
    conn.execute("DELETE FROM lookup_cache WHERE accession=?", (code,))
    return {"accession": code, "constraint": item, "revision": revision, "active": False}


def witness(conn, body, _role):
    accession = change_body(conn, body)
    code = accession["code"]
    item = reference(body, "constraint")
    current = constraint(conn, code, item)
    if not current["active"] or current["kind"] != "witness":
        raise BusinessError("This condition cannot be satisfied by a field witness", code="witness_unusable")
    decision = choice(body, "decision", DECISIONS)
    note = word(body, "note", minimum=6, maximum=180)
    receipt = reference(body, "receipt")
    conn.execute(
        "INSERT INTO care_witnesses VALUES (?,?,?,?,?,?)",
        (code, item, receipt, accession["revision"], decision, note),
    )
    conn.execute("DELETE FROM lookup_cache WHERE accession=?", (code,))
    return {"accession": code, "constraint": item, "revision": accession["revision"],
            "decision": decision, "receipt": receipt}


def active_rows(conn, code):
    query = (
        "SELECT code,action,kind,reason,evidence_ref "
        "FROM care_constraints WHERE accession=? AND active=1 ORDER BY code"
    )
    return [dict(row) for row in conn.execute(query, (code,))]


def witnesses(conn, accession):
    query = (
        "SELECT constraint_code,receipt,decision,note FROM care_witnesses "
        "WHERE accession=? AND accession_revision=? ORDER BY constraint_code"
    )
    rows = conn.execute(query, (accession["code"], accession["revision"]))
    return {row["constraint_code"]: dict(row) for row in rows}


def inspect(conn, accession, action):
    conditions = [rule for rule in active_rows(conn, accession["code"]) if rule["action"] in {action, "any"}]
    supplied = witnesses(conn, accession)
    exclusions, pending, receipts = [], [], []
    for rule in conditions:
        if rule["kind"] == "deny":
            exclusions.append(rule)
            continue
        proof = supplied.get(rule["code"])
        if proof and proof["decision"] == "rejected":
            exclusions.append({**rule, "rejection": proof["receipt"]})
        elif proof and proof["decision"] == "supported":
            receipts.append(proof["receipt"])
        else:
            pending.append(rule)
    if accession["care_state"] != "active":
        status = "intake_not_active"
    elif exclusions:
        status = "restricted"
    elif pending:
        status = "needs_witness"
    else:
        status = "supported"
    return {"status": status, "blocking": exclusions, "pending": pending, "witness_receipts": receipts}


def version_parts(conn, accession):
    return {"asset_revision": accession["revision"], "state": accession["care_state"],
            "conditions": active_rows(conn, accession["code"]), "witnesses": witnesses(conn, accession)}


def quote_permission(result):
    if result["status"] == "supported":
        return result["witness_receipts"]
    keys = {"intake_not_active": "Intake must finish physical care review",
            "restricted": "An item restriction excludes this care action",
            "needs_witness": "Independent on-item evidence is still required"}
    raise BusinessError(keys[result["status"]], code=result["status"])


def review(conn, body, role):
    code = reference(body, "accession")
    accession = intakes.record(conn, code)
    action = choice(body, "action", ACTIONS)
    result = inspect(conn, accession, action)
    if role == "viewer":
        return {"accession": code, "action": action, "status": result["status"]}
    return {"accession": code, "action": action, **result}


def coverage(conn, body, role):
    accession = intakes.record(conn, reference(body, "accession"))
    statuses = {}
    for action in sorted(ACTIONS):
        state = inspect(conn, accession, action)
        statuses[action] = {"status": state["status"],
                            "block_count": len(state["blocking"]),
                            "witness_count": len(state["pending"])}
        if role != "viewer":
            statuses[action]["pending_codes"] = [item["code"] for item in state["pending"]]
    supported = sorted(action for action, data in statuses.items() if data["status"] == "supported")
    return {"accession": accession["code"], "revision": accession["revision"], "actions": statuses, "eligible": supported}
