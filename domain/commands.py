"""The shared CLI and HTTP operation names for the conservation intake ledger."""
from domain import care_rules, glossary, intakes, labels, packets, retrieval

READ = {"admin", "operator", "viewer"}
WORK = {"admin", "operator"}
SUPERVISE = {"admin"}

OPERATIONS = {
    "intake.open": (intakes.register, WORK),
    "intake.view": (intakes.detail, READ),
    "intake.layer": (intakes.add_layer, WORK),
    "intake.care_state": (intakes.change_state, SUPERVISE),
    "intake.correct_context": (intakes.correct_label_context, SUPERVISE),
    "glossary.term": (glossary.add_term, SUPERVISE),
    "glossary.draft": (glossary.draft, WORK),
    "glossary.publish": (glossary.publish, SUPERVISE),
    "glossary.reviewed": (glossary.reviewed, READ),
    "glossary.compare": (glossary.compare, WORK),
    "glossary.cross_reference": (glossary.cross_reference, READ),
    "care.restrict": (care_rules.put, SUPERVISE),
    "care.remove": (care_rules.remove, SUPERVISE),
    "care.witness": (care_rules.witness, WORK),
    "care.inspect": (care_rules.review, READ),
    "care.coverage": (care_rules.coverage, READ),
    "lookup.search": (retrieval.search, READ),
    "lookup.choose": (retrieval.select, WORK),
    "lookup.view": (retrieval.detail, READ),
    "lookup.quote": (retrieval.source_quote, READ),
    "label.plan": (labels.register, WORK),
    "label.transcribe": (labels.transcribe, WORK),
    "label.view": (labels.view, READ),
    "label.lookup": (labels.lookup, WORK),
    "label.result": (labels.result, READ),
    "packet.issue": (packets.issue, SUPERVISE),
    "packet.view": (packets.read, READ),
    "packet.verify": (packets.check_digest, READ),
    "packet.batch": (packets.validate_batch, WORK),
    "packet.for_accession": (packets.for_accession, READ),
    "packet.summary": (packets.summary, READ),
}

NO_REPLAY = (
    {name for name in OPERATIONS if name.split(".")[0] in {"lookup", "packet", "care"}}
    | {"label.view", "label.lookup", "label.result"}
)


def worker_once(conn):
    """Bound old cache material while keeping immutable evidence and query provenance."""
    conn.execute(
        "DELETE FROM lookup_cache WHERE cache_key IN ("
        "SELECT cache_key FROM lookup_cache ORDER BY rowid DESC LIMIT -1 OFFSET 400)"
    )
