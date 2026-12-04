"""Rejoin numbered transcriptions of one damaged label before a combined reviewed lookup."""
import json
from unicodedata import normalize

from runtime.errors import BusinessError

from domain import care_rules, glossary, intakes, retrieval
from domain.contracts import LANGUAGES, choice, digest, found, integer, packed, reference, word
MAX_PLANNED_SHARDS = 24
MAX_SHARD_NUMBER = 99


def plan_record(conn, code):
    return found(
        conn, "SELECT * FROM label_plans WHERE code=?", (code,),
        "Label transcription plan does not exist", "label_missing",
    )


def planned_numbers(plan):
    return json.loads(plan["planned_shards"])


def current_shards(conn, code):
    """Collect the highest accepted version of every recorded shard number."""
    query = (
        "SELECT v.shard_no,v.version,v.text,v.source_ref,v.accepted_at "
        "FROM label_shard_versions v "
        "WHERE v.label=? AND v.version=("
        "SELECT max(other.version) FROM label_shard_versions other "
        "WHERE other.label=v.label AND other.shard_no=v.shard_no) "
        "ORDER BY v.shard_no"
    )
    return [dict(row) for row in conn.execute(query, (code,))]


def missing_numbers(plan, shards):
    recorded = {item["shard_no"] for item in shards}
    return [number for number in planned_numbers(plan) if number not in recorded]


def scope_of(plan):
    return plan["jurisdiction"], plan["source_language"], plan["target_language"]


def approved(conn, plan):
    return glossary.rows(conn, scope_of(plan))


def scope_matches(conn, plan):
    """The plan is pinned to the label context read when it was registered."""
    intake = intakes.record(conn, plan["accession"])
    pinned = (plan["jurisdiction"], plan["source_language"])
    if pinned != (intake["jurisdiction"], intake["source_language"]):
        return None
    return intake


def live_digest(plan, entries, shards, intake):
    """Bind one conclusion to exact shard versions, reviewed editions and physical state."""
    return digest([
        plan["code"], *scope_of(plan),
        [[item["shard_no"], item["version"], item["text"], item["source_ref"]] for item in shards],
        [[row["code"], row["edition"], row["publication_seq"]] for row in entries],
        intake["revision"], intake["care_state"],
    ])


def invalidate(conn, label, reason):
    conn.execute(
        "UPDATE label_results SET status='superseded', term_code=NULL, reason=? "
        "WHERE label=? AND status IN ('pending','recommended','manual_review')",
        (reason, label),
    )


def plan_view(plan, shards, missing, role):
    visible = {"label": plan["code"], "accession": plan["accession"],
               "jurisdiction": plan["jurisdiction"], "source_language": plan["source_language"],
               "target_language": plan["target_language"], "revision": plan["revision"],
               "planned_shards": planned_numbers(plan), "complete": not missing,
               "missing_shards": missing}
    if role == "viewer":
        visible["shards"] = [{"shard_no": item["shard_no"], "version": item["version"]} for item in shards]
    else:
        visible["shards"] = shards
    return visible


def register(conn, body, _role):
    code = reference(body, "label")
    intake = intakes.record(conn, reference(body, "accession"))
    target = choice(body, "target_language", LANGUAGES)
    if target == intake["source_language"]:
        raise BusinessError("A label plan requires a target language distinct from the label", 422)
    listed = body.get("shards")
    if not isinstance(listed, list) or not 1 <= len(listed) <= MAX_PLANNED_SHARDS:
        raise BusinessError("Provide between one and twenty-four planned shard numbers", 422)
    numbers = []
    for item in listed:
        if type(item) is not int or not 1 <= item <= MAX_SHARD_NUMBER:
            raise BusinessError("Shard numbers must be integers from 1 to 99", 422)
        if item in numbers:
            raise BusinessError("Planned shard numbers must be unique", 422, code="shard_duplicate")
        numbers.append(item)
    numbers.sort()
    conn.execute(
        "INSERT INTO label_plans(code,accession,jurisdiction,source_language,target_language,"
        "planned_shards,revision) VALUES (?,?,?,?,?,?,1)",
        (code, intake["code"], intake["jurisdiction"], intake["source_language"], target, packed(numbers)),
    )
    return plan_view(plan_record(conn, code), [], numbers, "operator")


def transcribe(conn, body, _role):
    label = reference(body, "label")
    plan = plan_record(conn, label)
    shard_no = integer(body, "shard_no", 1, MAX_SHARD_NUMBER)
    version = integer(body, "version", 1, 1_000_000)
    text = word(body, "text", minimum=1, maximum=160)
    citation = reference(body, "source_ref")
    if shard_no not in planned_numbers(plan):
        raise BusinessError("Transcribe only a shard number fixed at registration", code="shard_unplanned")
    highest = conn.execute(
        "SELECT max(version) FROM label_shard_versions WHERE label=? AND shard_no=?", (label, shard_no),
    ).fetchone()[0]
    if highest is not None and version <= highest:
        raise BusinessError("A late transcription cannot replace the accepted shard version",
                            code="shard_old_version")
    conn.execute(
        "INSERT INTO label_shard_versions(label,shard_no,version,text,source_ref) VALUES (?,?,?,?,?)",
        (label, shard_no, version, text, citation),
    )
    revision = plan["revision"] + 1
    conn.execute("UPDATE label_plans SET revision=? WHERE code=?", (revision, label))
    invalidate(conn, label, "A newer shard transcription was accepted")
    shards = current_shards(conn, label)
    missing = missing_numbers(plan, shards)
    return {"label": label, "shard_no": shard_no, "version": version, "revision": revision,
            "complete": not missing, "missing_shards": missing}


def shard_candidates(entries, text):
    """Every reviewed term this single fragment can evidence, without a rank cutoff.

    The top-five display cutoff of ``retrieval.score`` must not narrow the intersection,
    or a sixth matching term could be mistaken for a sole recommendation.
    """
    tokens = set(retrieval.terms(text))
    if not tokens:
        raise BusinessError("This shard has no searchable label text", code="shard_unsearchable")
    normalized = normalize("NFKC", text).strip().casefold()
    candidates = set()
    for row in entries:
        phrases = [row["phrase"].casefold(), *row["aliases"]]
        if tokens & retrieval.vector(row).keys() or normalized in phrases:
            candidates.add(row["code"])
    return candidates


def term_detail(conn, intake, row):
    state = care_rules.inspect(conn, intake, row["action"])
    return {"term": row["code"], "edition": row["edition"], "action": row["action"],
            "phrase": row["phrase"], "wording": row["wording"], "aliases": row["aliases"],
            "source_ref": row["source_ref"], "review_ref": row["review_ref"],
            "care_status": state["status"], "care_reason": care_status_reason(state)}


def care_status_reason(state):
    if state["status"] == "restricted":
        return "An item restriction excludes this care action"
    if state["status"] == "needs_witness":
        return "Independent on-item evidence is still required"
    if state["status"] == "intake_not_active":
        return "Intake must finish physical care review"
    return None


def conclusion(conn, plan, entries, shards):
    """Intersect per-shard reviewed candidates; only a sole common term is recommended."""
    per_shard = []
    for shard in shards:
        try:
            candidates = shard_candidates(entries, shard["text"])
        except BusinessError as error:
            if error.code != "shard_unsearchable":
                raise
            return None, shard["shard_no"]
        per_shard.append({"shard_no": shard["shard_no"], "version": shard["version"],
                          "matched": sorted(candidates)})
    common = set.intersection(*(set(item["matched"]) for item in per_shard)) if per_shard else set()
    payload = {"label": plan["code"], "plan_revision": plan["revision"], "shards": per_shard,
               "common_candidates": sorted(common)}
    if len(common) != 1:
        chosen = None
    else:
        chosen = next(row for row in entries if row["code"] == next(iter(common)))
    if chosen is None:
        payload.update({"status": "manual_review", "term": None,
                        "reason": "no_common_candidate" if not common else "multiple_common_candidates"})
        return payload, None
    intake = scope_matches(conn, plan)
    if intake is None:
        raise BusinessError("Intake label context changed; renew the label plan", code="label_stale")
    payload.update({"status": "recommended", "reason": None,
                    "term": term_detail(conn, intake, chosen)})
    return payload, None


def store(conn, label, result_code, plan, intake, entries, shards, payload, status, reason):
    version = live_digest(plan, entries, shards, intake)
    invalidate(conn, label, "A newer label result replaced this one")
    conn.execute("DELETE FROM label_results WHERE code=?", (result_code,))
    conn.execute(
        "INSERT INTO label_results(code,label,plan_revision,version_digest,status,term_code,payload,reason) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (result_code, label, plan["revision"], version, status,
         payload.get("term", {}).get("term") if payload.get("term") else None, packed(payload), reason),
    )
    row = dict(conn.execute("SELECT * FROM label_results WHERE code=?", (result_code,)).fetchone())
    return render(conn, row, "operator")


def render(conn, row, role):
    """Serve a stored attempt only while its shards, editions and physical state are current."""
    payload = json.loads(row["payload"])
    status = row["status"]
    output = {"result": row["code"], "label": row["label"], "plan_revision": row["plan_revision"],
              "stored_status": status}
    if status in {"pending", "superseded"}:
        output.update({"status": status, "reason": row["reason"]})
        for key in ("missing_shards", "failed_shard", "shards", "common_candidates"):
            if key in payload:
                output[key] = payload[key]
        return audience(output, role)
    plan = plan_record(conn, row["label"])
    intake = scope_matches(conn, plan)
    if intake is None:
        output.update({"status": "stale", "reason": "Intake label context changed; renew the label plan"})
        return audience(output, role)
    shards = current_shards(conn, row["label"])
    live = live_digest(plan, approved(conn, plan), shards, intake)
    if live != row["version_digest"] or plan["revision"] != row["plan_revision"]:
        output.update({"status": "stale",
                       "reason": "A newer shard transcription or reviewed translation exists"})
        return audience(output, role)
    output.update(payload)
    if status == "recommended":
        term = next((item for item in approved(conn, plan) if item["code"] == row["term_code"]), None)
        if term is None or term["edition"] != payload["term"]["edition"]:
            output.pop("term", None)
            output.update({"status": "stale",
                           "reason": "The recommended translation edition is no longer published"})
    return audience(output, role)


def audience(output, role):
    """A viewer sees public wording and current status, never private receipts."""
    if role != "viewer":
        return output
    visible = {key: output[key] for key in
               ("result", "label", "plan_revision", "status", "reason", "missing_shards",
                "failed_shard", "common_candidates") if key in output}
    term = output.get("term")
    if term and output.get("status") == "recommended":
        visible["term"] = {key: term[key] for key in ("term", "edition", "action", "wording", "care_status")}
    return visible


def lookup(conn, body, _role):
    label = reference(body, "label")
    result_code = reference(body, "result")
    plan = plan_record(conn, label)
    expected = integer(body, "expected_revision", 1, 1_000_000)
    if expected != plan["revision"]:
        raise BusinessError("A newer shard transcription exists; reload the label", code="label_stale")
    intake = scope_matches(conn, plan)
    if intake is None:
        raise BusinessError("Intake label context changed; renew the label plan", code="label_stale")
    shards = current_shards(conn, label)
    entries = approved(conn, plan)
    version = live_digest(plan, entries, shards, intake)
    previous = conn.execute("SELECT * FROM label_results WHERE code=?", (result_code,)).fetchone()
    if previous is not None:
        if previous["label"] != label:
            raise BusinessError("This result reference belongs to another label", code="label_result_conflict")
        if previous["status"] in {"recommended", "manual_review"} and previous["version_digest"] == version:
            return render(conn, dict(previous), "operator")
    missing = missing_numbers(plan, shards)
    if missing:
        payload = {"label": label, "plan_revision": plan["revision"], "shards": shards,
                   "common_candidates": [], "term": None, "status": "pending",
                   "reason": "shards_incomplete", "missing_shards": missing}
        return store(conn, label, result_code, plan, intake, entries, shards,
                     payload, "pending", "shards_incomplete")
    payload, failed = conclusion(conn, plan, entries, shards)
    if failed is not None:
        payload = {"label": label, "plan_revision": plan["revision"],
                   "shards": [{"shard_no": item["shard_no"], "version": item["version"]}
                              for item in shards],
                   "common_candidates": [], "term": None, "status": "pending",
                   "reason": "shard_search_failed", "failed_shard": failed}
        return store(conn, label, result_code, plan, intake, entries, shards,
                     payload, "pending", "shard_search_failed")
    return store(conn, label, result_code, plan, intake, entries, shards,
                 payload, payload["status"], payload["reason"])


def view(conn, body, role):
    label = reference(body, "label")
    plan = plan_record(conn, label)
    shards = current_shards(conn, label)
    missing = missing_numbers(plan, shards)
    return plan_view(plan, shards, missing, role)


def result(conn, body, role):
    code = reference(body, "result")
    row = dict(found(conn, "SELECT * FROM label_results WHERE code=?", (code,),
                     "Label result does not exist", "label_result_missing"))
    return render(conn, row, role)
