"""Review controlled private glossary translations as exact jurisdiction and language variants."""
import json
from unicodedata import normalize

from runtime.errors import BusinessError

from domain.contracts import ACTIONS, JURISDICTIONS, LANGUAGES, choice, found, integer, packed, reference, word


def locale(body):
    jurisdiction = choice(body, "jurisdiction", JURISDICTIONS)
    origin = choice(body, "source_language", LANGUAGES)
    target = choice(body, "target_language", LANGUAGES)
    if origin == target:
        raise BusinessError("Glossary versions require two distinct languages", 422)
    return jurisdiction, origin, target


def term(conn, code):
    return found(
        conn, "SELECT * FROM glossary_terms WHERE code=?", (code,),
        "Controlled care symbol is unknown", "term_missing",
    )


def add_term(conn, body, _role):
    code = reference(body, "term")
    action = choice(body, "action", ACTIONS)
    mark = word(body, "label_mark", minimum=3, maximum=80)
    conn.execute("INSERT INTO glossary_terms VALUES (?,?,?)", (code, action, mark))
    return term(conn, code)


def normalize_aliases(body, phrase):
    listed = body.get("aliases", [])
    if not isinstance(listed, list) or len(listed) > 12:
        raise BusinessError("Provide no more than twelve aliases", 422)
    exact = normalize("NFKC", phrase).casefold()
    checked = set()
    for candidate in listed:
        alias = word({"alias": candidate}, "alias", maximum=70)
        key = alias.casefold()
        if key == exact:
            raise BusinessError("An alias must differ from the canonical phrase", 422)
        if key in checked:
            raise BusinessError("Duplicate canonical alias", 422)
        checked.add(key)
    return sorted(checked)


def draft(conn, body, _role):
    code = reference(body, "term")
    term(conn, code)
    scope = locale(body)
    phrase = word(body, "phrase", minimum=2, maximum=100)
    wording = word(body, "wording", minimum=2, maximum=220)
    citation = reference(body, "source_ref")
    note = word(body, "notes", minimum=4, maximum=250)
    aliases = normalize_aliases(body, phrase)
    last = conn.execute(
        "SELECT coalesce(max(edition),0) FROM glossary_variants "
        "WHERE code=? AND jurisdiction=? AND source_language=? AND target_language=?",
        (code, *scope),
    ).fetchone()[0]
    if last != integer(body, "expected_edition", 0, 1_000_000):
        raise BusinessError("This glossary variant has newer review work", code="variant_stale")
    conn.execute(
        "INSERT INTO glossary_variants VALUES (?,?,?,?,?,?,?,?,?,?)",
        (code, *scope, last + 1, phrase, wording, packed(aliases), citation, note),
    )
    return lookup_variant(conn, code, scope, last + 1)


def lookup_variant(conn, code, scope, number):
    row = found(
        conn, "SELECT * FROM glossary_variants WHERE code=? AND jurisdiction=? AND source_language=? "
        "AND target_language=? AND edition=?", (code, *scope, number),
        "Translation variant not found for this exact scope", "variant_missing",
    )
    row["aliases"] = json.loads(row["aliases"])
    return row


def active_version(conn, code, scope):
    query = (
        "SELECT max(edition) FROM published_variants WHERE code=? AND jurisdiction=? "
        "AND source_language=? AND target_language=?"
    )
    return conn.execute(query, (code, *scope)).fetchone()[0] or 0


def publish(conn, body, role):
    if role != "admin":
        raise BusinessError("Independent glossary reviewer required", 403)
    code = reference(body, "term")
    scope = locale(body)
    number = integer(body, "edition", 1, 1_000_000)
    selected = lookup_variant(conn, code, scope, number)
    if number != active_version(conn, code, scope) + 1:
        raise BusinessError("Glossary approval must advance one version at a time", code="review_order")
    review = reference(body, "review_ref")
    opened = conn.execute(
        "INSERT INTO published_variants(code,jurisdiction,source_language,target_language,edition,review_ref) "
        "VALUES (?,?,?,?,?,?)",
        (code, *scope, number, review),
    ).lastrowid
    removed = conn.execute(
        "DELETE FROM lookup_cache WHERE accession IN "
        "(SELECT code FROM textile_accessions WHERE jurisdiction=? AND source_language=?)",
        scope[:2],
    ).rowcount
    return {**selected, "review_ref": review, "publication_seq": opened, "invalidated_cache_rows": removed}


def rows(conn, scope):
    query = (
        "SELECT g.*, t.action,t.label_mark,p.review_ref,p.publication_seq "
        "FROM published_variants p JOIN glossary_variants g USING(code,jurisdiction,source_language,target_language,edition) "
        "JOIN glossary_terms t ON t.code=g.code WHERE g.jurisdiction=? AND g.source_language=? AND g.target_language=? "
        "AND p.edition=(SELECT max(other.edition) FROM published_variants other WHERE "
        "other.code=g.code AND other.jurisdiction=g.jurisdiction AND other.source_language=g.source_language "
        "AND other.target_language=g.target_language) ORDER BY g.code"
    )
    output = []
    for row in conn.execute(query, scope):
        converted = dict(row)
        converted["aliases"] = json.loads(converted["aliases"])
        output.append(converted)
    return output


def reviewed(conn, body, _role):
    return {"jurisdiction": body.get("jurisdiction"), "variants": rows(conn, locale(body))}


def compare(conn, body, _role):
    code = reference(body, "term")
    scope = locale(body)
    number = integer(body, "edition", 1, 1_000_000)
    current = lookup_variant(conn, code, scope, number)
    old_number = active_version(conn, code, scope)
    old = lookup_variant(conn, code, scope, old_number) if old_number else None
    result = {"edition": current, "reviewed_edition": old_number, "differences": {}}
    for field in ("phrase", "wording", "aliases", "source_ref", "notes"):
        before = old[field] if old else None
        if current[field] != before:
            result["differences"][field] = {"previous": before, "proposed": current[field]}
    return result


def cross_reference(conn, body, _role):
    code = reference(body, "term")
    term_info = term(conn, code)
    active = conn.execute(
        "SELECT jurisdiction,source_language,target_language,max(edition) AS edition "
        "FROM published_variants WHERE code=? GROUP BY jurisdiction,source_language,target_language "
        "ORDER BY jurisdiction,source_language,target_language", (code,),
    )
    return {"term": term_info, "scope_editions": [dict(row) for row in active]}
