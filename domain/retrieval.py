"""Find reviewed scoped terms with lexical ranks, exact phrase evidence and cache freshness."""
from collections import Counter
import json
from math import log
import re
from unicodedata import normalize

from runtime.errors import BusinessError

from domain import care_rules, glossary, intakes
from domain.contracts import digest, found, packed, reference, word

CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]+")
WORDS = re.compile(r"[a-z0-9]+|[\u3040-\u30ff\u3400-\u9fff]+", re.I)
STOP = {"a", "an", "and", "at", "can", "do", "for", "how", "i", "is", "of", "the", "to", "we", "what"}


def terms(text):
    words = WORDS.findall(normalize("NFKC", text).casefold())
    result = []
    for token in words:
        if CJK.fullmatch(token):
            result.extend(token)
            result.extend(token[i:i + 2] for i in range(len(token) - 1))
        elif token not in STOP:
            result.append(token)
    return result


def catalogue(conn, accession, locale):
    rows = glossary.rows(conn, locale)
    version = digest([list(locale), care_rules.version_parts(conn, accession),
                      [(row["code"], row["edition"], row["publication_seq"]) for row in rows]])
    return rows, version


def vector(row):
    components = [row["phrase"], row["phrase"], " ".join(row["aliases"]), row["wording"], row["label_mark"]]
    return Counter(terms(" ".join(components)))


def score(rows, query):
    tokens = set(terms(query))
    if not tokens or not rows:
        return []
    documents = [vector(row) for row in rows]
    lengths = [sum(doc.values()) for doc in documents]
    average = (sum(lengths) / len(lengths)) or 1
    df = Counter(key for doc in documents for key in tokens & doc.keys())
    normalized = normalize("NFKC", query).strip().casefold()
    ranked = []
    for row, doc, length in zip(rows, documents, lengths, strict=True):
        common = tokens & doc.keys()
        if not common:
            continue
        strength = 0.0
        for token in sorted(common):
            inverse = log(1 + (len(rows) - df[token] + .5) / (df[token] + .5))
            freq = doc[token]
            strength += inverse * 2.2 * freq / (freq + 1.2 * (.25 + .75 * length / average))
        phrases = [row["phrase"].casefold(), *row["aliases"]]
        exact = normalized in phrases
        if exact:
            strength += 3
        ranked.append({"term": row["code"], "edition": row["edition"], "action": row["action"],
                       "score": round(strength, 6), "matched": sorted(common), "exact": exact,
                       "wording": row["wording"], "source_ref": row["source_ref"], "review_ref": row["review_ref"]})
    return sorted(ranked, key=lambda row: (-row["score"], row["term"]))[:5]


def fresh(conn, code):
    recorded = lookup(conn, code)
    intake = intakes.record(conn, recorded["accession"])
    locale = (intake["jurisdiction"], recorded["source_language"], recorded["target_language"])
    if intake["source_language"] != recorded["source_language"]:
        raise BusinessError("Intake label context changed; renew the lookup", code="lookup_stale")
    _, live = catalogue(conn, intake, locale)
    if recorded["version_digest"] != live:
        raise BusinessError("Intake constraints or glossary edition changed; renew the lookup", code="lookup_stale")
    return recorded, intake, locale


def lookup(conn, code):
    row = found(conn, "SELECT * FROM lookup_sessions WHERE code=?", (code,), "Glossary lookup not found", "lookup_missing")
    row["hits"] = json.loads(row["hits"])
    return row


def filters(role, hits):
    if role != "viewer":
        return hits
    return [{key: row[key] for key in ("term", "edition", "action", "score", "wording", "care_status")} for row in hits]


def search(conn, body, role):
    code = reference(body, "accession")
    lookup_code = reference(body, "lookup")
    query = word(body, "query", minimum=2, maximum=220)
    intake = intakes.record(conn, code)
    locale = intakes.linked_glossary_scope(intake, body)
    entries, version = catalogue(conn, intake, locale)
    key = digest([code, query.casefold(), version])
    hit = conn.execute("SELECT found FROM lookup_cache WHERE cache_key=?", (key,)).fetchone()
    if hit:
        matches = json.loads(hit["found"])
    else:
        matches = score(entries, query)
        for match in matches:
            match["care_status"] = care_rules.inspect(conn, intake, match["action"])["status"]
        conn.execute("INSERT INTO lookup_cache VALUES (?,?,?,?,?)", (key, code, query, packed(matches), version))
    first = matches[0] if matches else None
    separated = first and (len(matches) == 1 or first["score"] - matches[1]["score"] >= .8)
    proposed = first["term"] if separated else None
    conn.execute(
        "INSERT INTO lookup_sessions(code,accession,query,source_language,target_language,version_digest,hits,selected_term) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (lookup_code, code, query, locale[1], locale[2], version, packed(matches), proposed),
    )
    return {"lookup": lookup_code, "results": filters(role, matches), "cache_hit": bool(hit),
            "status": "found" if proposed else "choose_term" if matches else "no_reviewed_match",
            "selected_term": proposed, "version_digest": version}


def select(conn, body, _role):
    code = reference(body, "lookup")
    selected = reference(body, "term")
    record, _, _ = fresh(conn, code)
    if selected not in {candidate["term"] for candidate in record["hits"]}:
        raise BusinessError("Select only a returned reviewed translation", code="selection_missing")
    if conn.execute("SELECT 1 FROM care_packets WHERE lookup_code=?", (code,)).fetchone():
        raise BusinessError("An issued evidence packet fixes the selected glossary term", code="selection_frozen")
    conn.execute("UPDATE lookup_sessions SET selected_term=? WHERE code=?", (selected, code))
    return {"lookup": code, "selected_term": selected}


def detail(conn, body, role):
    code = reference(body, "lookup")
    selected, _, _ = fresh(conn, code)
    selected["hits"] = filters(role, selected["hits"])
    return selected


def source_quote(conn, body, role):
    recorded, intake, locale = fresh(conn, reference(body, "lookup"))
    term_code = reference(body, "term")
    selected = next((row for row in recorded["hits"] if row["term"] == term_code), None)
    if selected is None:
        raise BusinessError("Requested quote was not retrieved for this intake", code="selection_missing")
    permitted = care_rules.inspect(conn, intake, selected["action"])
    return {"lookup": recorded["code"], "locale": list(locale), "care_status": permitted["status"],
            "quote": filters(role, [selected])[0]}
