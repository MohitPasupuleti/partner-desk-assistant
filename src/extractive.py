"""Local R3 baseline. Return one complete source excerpt or no candidate.

Only call select_quote after the retrieval, evidence and masking gates.
No prompts, golden labels, filenames or question IDs drive sentence ranking.
"""
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
from pathlib import PurePosixPath
import re
from zipfile import ZipFile

from .accept import normalize_words
from .bm25_tokenizer import tokenize
from .ingest import decode_text
from .retrieve import ROOT
from .topics import clauses, find_topic, strength


@lru_cache(maxsize=1)
def _locations():
    """Use the same approved local snapshot as the retriever. Restart after rebuilds."""
    path = ROOT / "data/clean/metadata.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]
    return {row["file"]: row["archive_path"] for row in rows}


@lru_cache(maxsize=40)
def source_lines(filename, digest):
    """Read only the requested file, including nested ZIP members, without extraction."""
    member = _locations()[filename]
    if PurePosixPath(member).name != filename:
        raise ValueError("Source filename mismatch. Rebuild the approved corpus.")
    archive = ROOT / "handover/partner_desk_handover.zip"
    for part in member.split("!/"):
        with ZipFile(archive) as pack:
            raw = pack.read(part)
        archive = BytesIO(raw)
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Agreement source changed. Stop and review the handover.")
    text = decode_text(raw, member)[1]
    return tuple(line.rstrip("\r") for line in text.split("\n"))


# Use BM25's tokenizer with a small set of inflection groups for sentence ranking.
_SKIP = set("""
    a an and are as at be been by can could do does did for from give given have has
    how i if in is it its many may me much must of on or our please required shall
    should tell that the their there this to under us was we what when where which
    who will with would you agreement contract clause section article party parties
    either about say says any my need apply applies
""".split())
_FORMS = {
    "terminate": "terminates terminated terminating termination",
    "renew": "renews renewal renewed renewing renewals",
    "confidential": "confidentiality",
    "assign": "assignment assignments assigned",
    "pay": "payment payments paid payable",
    "amend": "amendments amendment amended",
    "notice": "notices",
    "fee": "fees",
    "day": "days",
    "month": "months",
    "year": "years",
}
_NORMAL = {word: base for base, variants in _FORMS.items() for word in variants.split()}
_PRIVATE = re.compile(r"\[REDACTED_|\b(?:e-?mail|telephone|phone|fax|bank account|"
                      r"account number|payment reference|contact details|signature)\b|@|https?://", re.I)
_QUALIFIER = re.compile(r"^(?:however|unless|except|provided|subject to|notwithstanding|but\b|"
                        r"this (?:does not|shall not|excludes)|as an exception)", re.I)
_RULE = re.compile(r"\b(?:shall|must|may|will|can|cannot|agree\w*|require\w*|"
                   r"oblig\w+|entitled|prohibited|permitted|is|are|means|"
                   r"terminat\w*|renew\w*|expire\w*|governed|effective)\b", re.I)
_TIME = re.compile(r"\b(?:day|week|month|year|hour)s?\b|immediat\w*|\b\d{4}\b", re.I)
_ABBREV = re.compile(r"\b(?:Inc|Corp|Ltd|No|Sec|Art|Mr|Ms|Dr|[A-Z])\.$")
_DURATION = re.compile(r"\b(\d+)[ -]+((?:calendar |business |working )?(?:day|week|month|year|hour))s?\b", re.I)


def _terms(text):
    return {_NORMAL.get(t, t) for t in tokenize(text)
            if t not in _SKIP and not t.startswith(("agr-", "agr_", "doc_"))}


def _sentences(lines, first, last):
    """Stay within one original line. Never truncate to fit the word limit."""
    for pos in range(first - 1, last):
        line = lines[pos].strip()
        # A new paragraph introducing an exception may change the previous rule.
        following = next((s.strip() for s in lines[pos+1:] if s.strip()), "")
        # Keep the exact whitespace between a rule and a following exception.
        offsets = [0]
        for boundary in re.finditer(r'(?<=[.!?])\s+(?=[A-Z])', line):
            if not _ABBREV.search(line[:boundary.start()]):
                offsets.append(boundary.end())
        offsets.append(len(line))
        parts = [line[a:b].rstrip() for a, b in zip(offsets, offsets[1:])]
        for i, part in enumerate(parts):
            if not part or part[-1] not in ".!?" or _QUALIFIER.match(part):
                continue
            end = i + 1
            while end < len(parts) and _QUALIFIER.match(parts[end]):
                end += 1
            if end == len(parts) and _QUALIFIER.match(following):
                continue
            # Slice rather than rejoining, so all original spacing is retained.
            quote = line[offsets[i]:offsets[end]].rstrip()
            if quote.endswith((".", "!", "?")) and 5 <= len(re.findall(r"[a-z0-9]+", quote.lower())) <= 120:
                yield quote


def _quotes(passage, source, lines, topic):
    """Offer whole clauses on a known topic. Otherwise offer single sentences."""
    if topic is None:
        yield from _sentences(lines, passage.start_line, passage.end_line)
        return
    original = "\n".join(lines)
    offset = len("\n".join(lines[:passage.start_line - 1]))
    for clause in clauses(source["text"]):
        start = original.find(clause, offset)
        before, after = original[:start], original[start + len(clause):].lstrip()
        # A page break can cut a sentence. Never offer half a rule or hide an exception that follows.
        cut_before = before.rstrip(" \t")[-1:] not in ("", *"\n.;:!?") or (
            clause[0].islower() and before.rstrip()[-1:] not in ("", *".;:!?"))
        cut_after = (clause[-1] not in ".;:!?" and after[:1].islower()) or _QUALIFIER.match(after)
        if start >= 0 and not cut_before and not cut_after:
            yield clause


def select_quote(context, chunks, mask_text, *, excluded_quotes=()):
    """Pick the clause that states a rule on the topic asked about.

    Without a known topic, rank sentences by overlap, BM25 rank and source order.

    Pass previously rejected quote strings from this request on a retry.
    Compare them as the verifier does, but return the original source wording.
    """
    if (context.status != "ready_for_local_checks" or context.scope != "LOCAL_ONLY"
            or context.external_model_allowed is not False):
        return None
    # A masked name does not change what is asked. Any other private detail still stops here.
    question = context.question.replace("[REDACTED_PERSON]", "")
    if _PRIVATE.search(question):
        return None
    topic = find_topic(question)
    terms = _terms(question)
    numbers = {t for t in terms if t[0].isdigit()}
    durations = set(_DURATION.findall(question.lower()))
    qualifiers = terms & {"without", "except", "unless", "before", "after"}
    topics = terms - numbers - {"day", "month", "year", "period", "written", "not", "without"}
    if not topics and not topic:
        return None
    needs_time = re.search(r"\b(?:how (?:long|many)|when|notice period|how much notice|deadline)\b",
                           question, re.I)
    rejected = {tuple(normalize_words(text)) for text in excluded_quotes}
    found = []
    for p in context.passages:
        src = chunks.get(p.chunk_id)
        if (not src or src.get("scope") != "LOCAL_ONLY" or src.get("external_model_allowed") is not False
                or any(src.get(k) != getattr(p, k) for k in
                       ("file", "instrument", "start_line", "end_line", "chunk_id"))):
            return None
        lines = source_lines(p.file, src["source_sha256"])
        if not 1 <= p.start_line <= p.end_line <= len(lines):
            return None
        for quote in _quotes(p, src, lines, topic):
            # The same sentence can occur in more than one retrieved chunk.
            if rejected and tuple(normalize_words(quote)) in rejected:
                continue
            if quote not in src["text"] or quote not in p.text or _PRIVATE.search(quote):
                continue
            if topic:
                if fit := strength(topic, quote):
                    found.append(((fit, -p.rank), p.file, quote))
                continue
            if (not _RULE.search(quote) or (needs_time and not _TIME.search(quote))):
                continue
            words = _terms(quote)
            hits = terms & words
            # Conservative starting rule. Do not treat the BM25 score as confidence.
            if (not topics.intersection(words) or not (numbers | qualifiers) <= words
                    or not durations <= set(_DURATION.findall(quote.lower()))
                    or len(hits) < min(2, len(terms)) or 2 * len(hits) < len(terms)):
                continue
            found.append(((len(hits), -p.rank), p.file, quote))
    for _, filename, quote in sorted(found, key=lambda item: item[0], reverse=True):
        # A name may be detected in the isolated sentence but missed in the passage.
        masked, reason = mask_text(quote)
        if not reason and masked == quote:
            return {"file": filename, "quote": quote}
        if topic is None:
            return None
    return None
