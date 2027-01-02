"""R3 local extractive baseline. Run from the repository root:

    python -m src.run --demo             # fictional request and reply
    python -m src.run --retrieval-demo   # real local BM25, metadata only
    python -m src.run --evidence-demo    # local eligibility checks, no text
    python -m src.run --masking-demo     # local routing only, no private values

    python -m src.run --extractive-demo  # real probes, private file, counts only
    python -m src.run --questions data/index/questions.jsonl
"""
import argparse
import csv
from dataclasses import dataclass, field
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from threading import Lock

from .chunking import DOCUMENT_FIELDS
from .chunking_experiment import HOLD_FLAGS, INCLUDE
from .extractive import select_quote
from .retrieve import DEFAULT_K, ROOT, Retriever, normalize_id, read_metadata, summary
from .topics import find_topic


_engine = None
_load_lock = Lock()


def get_retriever():
    """Share one validated snapshot across batch workers. Restart after a rebuild."""
    global _engine
    with _load_lock:
        if _engine is None:
            _engine = Retriever()
        return _engine


def decline(reason):
    return {"route": "decline", "answer": reason, "citations": []}


def validate_reply(reply):
    """Check the output format. Evidence and privacy checks belong before this."""
    if not isinstance(reply, dict) or set(reply) != {"route", "answer", "citations"}:
        raise ValueError("Expected route, answer and citations only")
    route, text, citations = reply["route"], reply["answer"], reply["citations"]
    if not isinstance(text, str) or not text.strip() or not isinstance(citations, list):
        raise ValueError("Expected a nonempty response and a list of citations")
    if route == "decline":
        if citations:
            raise ValueError("A decline cannot include citations")
        return reply
    if route != "answer" or not 1 <= len(citations) <= 3:
        raise ValueError("Use answer with one to three citations or decline with none")
    for citation in citations:
        if not isinstance(citation, dict) or set(citation) != {"file", "quote"}:
            raise ValueError("Expected file and quote only")
        filename, quote = citation["file"], citation["quote"]
        if not isinstance(filename, str) or not re.fullmatch(r"doc_[0-9]{4}\.txt", filename):
            raise ValueError("Use the original agreement filename without a path")
        # Match the client's word counting for punctuation and line breaks.
        if not isinstance(quote, str) or not 5 <= len(re.findall(r"[a-z0-9]+", quote.lower())) <= 120:
            raise ValueError("A quotation must contain 5 to 120 words")
    return reply


def request_fields(request):
    """Reject extra fields such as golden labels before retrieval."""
    if not isinstance(request, dict) or set(request) != {"qid", "agreement_id", "question"}:
        raise ValueError("Expected qid, agreement_id and question only")
    qid, question = request["qid"], request["question"]
    if not isinstance(qid, str) or not qid.strip():
        raise ValueError("Each request needs a nonempty question ID")
    return {"qid": qid, "agreement_id": normalize_id(request["agreement_id"]),
            "question": question.strip() if isinstance(question, str) else ""}


def retrieve_candidates(*, qid, agreement_id, question):
    """Private local evidence. Use summary() for any terminal display."""
    # A known topic has its own clause test, so read the whole agreement.
    return get_retriever().retrieve(qid=qid, agreement_id=agreement_id, question=question,
                                   top_k=None if find_topic(question) else DEFAULT_K)


# Provisional local review rules. Incompleteness alone does not exclude a file.
REVIEW_FLAGS = HOLD_FLAGS | {
    "MAY_BE_IN_LOST_PART", "TEXT_LEFT_BLANK", "MASKED_ON_PURPOSE",
    "VERSION_UNRESOLVED", "DEPENDS_ON_OTHER_DOCUMENT",
    "TRANSFER_NOT_SHOWN", "SIGNING_NOT_SHOWN", "LATER_PAPER_CHANGES_CLAUSE",
    "OTHER_DOCUMENT_CONTROLS", "SIGNING_INCONSISTENT", "SIGNATURE_BLANK", "PARTLY_SIGNED",
}


def _stems(text):
    return {w[:6] for w in re.findall(r"[a-z]+", text.lower())} - {"a", "and", "during", "for", "of", "withou"}


def _on_absent_topic(flags, question):
    """The review found no clause on this topic, so its nearest text cannot answer a question about it."""
    # shortcut: compares word beginnings, so a reworded question can miss its topic.
    # Replace when the answer step can judge meaning.
    asked = _stems(question)
    topics = [f.partition(":")[2] for f in flags if f.startswith("NO_CLAUSE_FOUND")]
    return any(not topic or asked & _stems(topic) for topic in topics)


@dataclass(frozen=True)
class Evidence:
    """Private, local handoff. Only the demo's selected metadata may be printed."""
    status: str
    reason: str
    passages: tuple = field(default=(), repr=False)
    withheld_ranks: tuple = ()


def _local_only(record):
    return (isinstance(record, dict) and record.get("scope") == "LOCAL_ONLY"
            and record.get("external_model_allowed") is False)


def _metadata_only(row):
    # A signing date can support identity without establishing the effective date.
    if (row["party_a_status"] != "MATCH" or row["party_b_status"] != "MATCH"
            or row["file_reference_note"]):
        return False
    # Both parties and the law match. The register only gives another date.
    if row["law_status"] == "MATCH" and row["date_status"] in {"MISMATCH", "OTHER_ROLE"}:
        return True
    if row["date_role_strength"] != "strong":
        return False
    if row["date_status"] == "OTHER_ROLE":
        return row["date_role"] == "execution_date" and row["law_status"] in {"MATCH", "MISSING"}
    roles = row["date_role"].split(" + ")
    return (row["date_status"] == "MATCH" and row["law_status"] == "MISMATCH"
            and ("agreement_date" in roles or "effective_date" in roles))


def _corroborated(file):
    """Every audited row tied to this file in the current handover must pass."""
    try:
        stamp = json.loads((ROOT / "results/inspection_inputs.json").read_bytes())
        report = ROOT / "results/register_consistency.csv"
        data = report.read_bytes()
        policy = json.loads((ROOT / "docs/review/local_baseline.json").read_bytes())
        if (sha256(data).hexdigest() != stamp["reports"][report.name]
                or stamp["inputs"]["handover/partner_desk_handover.zip"] != policy["zip_sha256"]):
            return False
        rows = [r for r in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))) if r["file"] == file]
        meta, = [m for m in read_metadata(ROOT) if m["file"] == file]
        return meta["register_lines"].split() == [r["register_line"] for r in rows] and all(map(_metadata_only, rows))
    except (OSError, ValueError, KeyError, TypeError, csv.Error):
        return False


def _verified_passage(p, engine, group, rank, link):
    """Bind the candidate to the Retriever's validated corpus snapshot."""
    if not _local_only(p) or not isinstance(p.get("chunk_id"), str):
        return False
    source = engine.chunks.get(p["chunk_id"])
    if not source or {k: v for k, v in p.items() if k not in ("rank", "score")} != source:
        return False
    rules, flags = p.get("restrictions"), p.get("flags")
    first, last = p.get("start_line"), p.get("end_line")
    start, end = p.get("start_char"), p.get("end_char_exclusive")
    score = p.get("score")
    return (
        p.get("agreement_group") == group and p.get("file") == engine.files.get(group)
        and isinstance(p.get("file"), str) and re.fullmatch(r"doc_[0-9]{4}\.txt", p["file"]) is not None
        and type(p.get("rank")) is int and p["rank"] == rank
        and type(score) in (float, int) and math.isfinite(score)
        and all(type(n) is int for n in (first, last, start, end))
        and 1 <= first <= last and 0 <= start < end
        and isinstance(p.get("text"), str) and len(p["text"]) == end - start
        and isinstance(p.get("instrument"), str) and bool(p["instrument"].strip())
        and isinstance(flags, list) and all(isinstance(f, str) for f in flags)
        and isinstance(rules, dict) and all(key in rules for key in DOCUMENT_FIELDS)
        and rules["status"] == INCLUDE and rules["register_link"] == link
    )


def check_evidence(request):
    """Check scope and provenance before selecting candidates for local masking."""
    fields = request_fields(request)
    if not fields["agreement_id"]:
        return Evidence("decline", "invalid_id")
    if not fields["question"]:
        return Evidence("decline", "empty_question")
    engine = get_retriever()
    group, link = engine.links.get(fields["agreement_id"], (None, "unknown_agreement"))
    if group is None:
        return Evidence("needs_review", "unresolved_id")
    differs = link == "REGISTER_DIFFERS"
    if link != "REGISTER_FITS" and not (differs and _corroborated(engine.files.get(group))):
        return Evidence("needs_review", "register_difference")
    result = retrieve_candidates(**fields)
    if (not _local_only(result) or result.get("qid") != fields["qid"]
            or result.get("agreement_id") != fields["agreement_id"]
            or result.get("warnings") != ([link] if differs else [])):
        return Evidence("needs_review", "unverified_result")
    hits = result.get("passages")
    if result.get("status") == "no_match" and hits == []:
        return Evidence("decline", "no_match")
    if (result.get("status") != "retrieved" or result.get("reason") is not None
            or not isinstance(hits, list) or not hits
            or (len(hits) > DEFAULT_K and not find_topic(fields["question"]))):
        return Evidence("needs_review", "unverified_result")

    kept, withheld, seen = [], [], set()
    for rank, passage in enumerate(hits, 1):
        if (not _verified_passage(passage, engine, group, rank, link)
                or passage["chunk_id"] in seen):
            return Evidence("needs_review", "invalid_source")
        seen.add(passage["chunk_id"])
        # A later step still has to verify relevance, conditions and exact quotes.
        if (REVIEW_FLAGS.intersection(passage["flags"])
                or _on_absent_topic(passage["flags"], fields["question"])
                or len(re.findall(r"[a-z0-9]+", passage["text"].lower())) < 5):
            withheld.append(rank)
        else:
            kept.append(passage)
    if not kept:
        return Evidence("needs_review", "no_usable_passage", withheld_ranks=tuple(withheld))
    if len({p["instrument"] for p in kept}) != 1:
        return Evidence("needs_review", "multiple_instruments")
    return Evidence("ready_for_masking", "checked", tuple(kept), tuple(withheld))


# The Step 4E probes motivate these checks. Compare ordered occurrences, including
# repeated words. This is a warning system, not a proof of meaning or privacy.
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
          r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_MARKERS = {
    "condition": r"\b(?:no|not|unless|except|without|neither|nor|shall|must|may|provided\s+that)\b",
    "duration": r"\b\d+[\s-]+(?:(?:calendar|working|business)\s+)?(?:days?|months?|years?|weeks?|hours?)\b",
    "section": r"\b(?:section|clause|article)\s+\d+(?:\.\d+)*\b",
    "calendar": rf"\b(?:{_DAY}[\s.,-]+{_MONTH}|{_MONTH}[\s.,-]+{_DAY})[\s.,-]+\d{{4}}\b",
    "numeric_date": r"\b(?:\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})\b",
}


@dataclass(frozen=True)
class MaskedPassage:
    """Only copy the source locator and masked text. Offsets apply to originals."""
    rank: int
    chunk_id: str
    file: str
    instrument: str
    start_line: int
    end_line: int
    text: str = field(repr=False)


@dataclass(frozen=True)
class MaskedContext:
    """Local working copy. Keep the original Evidence separate for quote checks."""
    status: str
    reason: str
    question: str = field(default="", repr=False)
    passages: tuple = field(default=(), repr=False)
    register_differs: bool = False
    incomplete: bool = False
    scope: str = field(default="LOCAL_ONLY", init=False)
    external_model_allowed: bool = field(default=False, init=False)


def _mask_text(text):
    # The spaCy model loads only for eligible requests. Missing dependencies
    # should stop the run rather than produce an apparently valid evaluation.
    from .mask import mask_text
    return mask_text(text)


def _mask_checked(text):
    """Return (masked copy, reason). Never include private input in an error."""
    if not isinstance(text, str) or not text.strip():
        return "", "mask_failed"
    try:
        masked = _mask_text(text)
    except (ValueError, TypeError, RuntimeError):
        return "", "mask_failed"
    if not isinstance(masked, str) or not masked.strip():
        return "", "mask_failed"
    for kind, pattern in _MARKERS.items():
        if re.findall(pattern, text.lower()) != re.findall(pattern, masked.lower()):
            return "", "changed_" + kind
    if not re.search(r"\w", re.sub(r"\[REDACTED_[A-Z_]+\]", "", masked)):
        return "", "mask_failed"
    return masked, None


def mask_evidence(evidence, question):
    """Graph node for the Evidence returned by check_evidence on this request.

    Do not log either object or put them in external tracing or checkpoints.
    Withhold each passage that fails a check, and the entire context if none is left.
    """
    if evidence.status in ("decline", "needs_review"):
        return MaskedContext(evidence.status, evidence.reason)
    if (evidence.status != "ready_for_masking" or not evidence.passages
            or any(not _local_only(p) for p in evidence.passages)):
        return MaskedContext("needs_review", "unverified_result")

    masked_question, reason = _mask_checked(question)
    if reason:
        return MaskedContext("needs_review", reason)
    copies, failed = [], None
    for p in evidence.passages:
        text, reason = _mask_checked(p.get("text"))
        if reason:
            failed = failed or reason
            continue
        copies.append(MaskedPassage(p["rank"], p["chunk_id"], p["file"], p["instrument"],
                                    p["start_line"], p["end_line"], text))
    if not copies:
        return MaskedContext("needs_review", failed)
    # All retained passages have already been checked against the same link.
    differs = evidence.passages[0].get("restrictions", {}).get("register_link") == "REGISTER_DIFFERS"
    incomplete = failed is not None or any("REVIEW_REQUIRED" in p.get("flags", ()) for p in evidence.passages)
    return MaskedContext("ready_for_local_checks", "masked", masked_question, tuple(copies), differs, incomplete)


def add_warnings(context, quote):
    """Put what the desk must know before the agreement's own words."""
    notes = []
    if getattr(context, "register_differs", False):
        notes.append("The register differs from the agreement.")
    if getattr(context, "incomplete", False):
        notes.append("Part of this agreement may be missing or hidden.")
    return " ".join([*notes, "The agreement says:\n"]) + quote if notes else quote


def prepare_context(request):
    """Run the local steps once. Only an eligible request reaches the masker."""
    evidence = check_evidence(request)
    return mask_evidence(evidence, request["question"])


def pipeline(request):
    """Return a verified verbatim excerpt or decline. Never infer missing terms."""
    context = prepare_context(request)
    if context.status == "ready_for_local_checks":
        cite = select_quote(context, get_retriever().chunks, _mask_checked)
        if cite is None:
            return decline("I could not verify a sufficiently relevant clause in this agreement.")
        return validate_reply({"route": "answer", "answer": add_warnings(context, cite["quote"]), "citations": [cite]})
    messages = {
        "invalid_id": "Please provide a valid agreement ID.",
        "empty_question": "Please provide a question about the agreement.",
        "unresolved_id": "Please confirm the agreement reference.",
        "register_difference": "The agreement and register differ. Please verify the reference.",
        "no_match": "The search found no matching evidence in this agreement.",
        "mask_failed": "Privacy masking needs manual review.",
    }
    return decline(messages.get(context.reason, "The evidence needs manual review."))


def run_batch(requests, destination):
    """Only publish a complete local JSONL file. Never print private values."""
    seen, answered = set(), 0
    temp = None
    try:
        with NamedTemporaryFile(mode="w", dir=destination.parent, encoding="utf-8",
                                newline="\n", delete=False) as stream:
            temp = Path(stream.name)
            for row in requests:
                qid = request_fields(row)["qid"]
                if qid in seen:
                    raise ValueError("Duplicate qid in question file")
                seen.add(qid)
                reply = validate_reply(pipeline(row))
                answered += reply["route"] == "answer"
                stream.write(json.dumps({"qid": qid, **reply}, ensure_ascii=False) + "\n")
            if not seen:
                raise ValueError("No questions supplied")
        temp.replace(destination)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return len(seen), answered


def _development_requests():
    # The six Step 4E development probes across every register ID, including holds.
    probes = ("material breach 60 days written notice", "payment terms fees invoice",
              "amendment effective date renewal", "termination notice",
              "confidentiality obligations", "notices email address contact phone bank account")
    for i, key in enumerate(sorted(get_retriever().links), 1):
        for j, question in enumerate(probes, 1):
            yield {"qid": f"dev-{i:02d}-{j}", "agreement_id": key, "question": question}


def batch_cli(path):
    folder = Path(__file__).resolve().parents[1] / "data/index"
    if not folder.is_dir() or folder.resolve() != folder:
        raise ValueError("Build the local index first")
    if path is None:
        dest = folder / "thin_demo.jsonl"
        total, answered = run_batch(_development_requests(), dest)
    else:
        dest = folder / "thin_answers.jsonl"
        if path.resolve() == dest.resolve():
            raise ValueError("Input and output must differ")
        with path.open(encoding="utf-8-sig") as f:
            total, answered = run_batch((json.loads(line) for line in f if line.strip()), dest)
    print(f"Local only | {total} questions | {answered} answers | {total-answered} declines"
          f" | data/index/{dest.name}")


def _demo_id(filename):
    """For development demos only. Never infer IDs from real questions."""
    engine = get_retriever()
    ids = [key for key, (group, _) in engine.links.items()
           if engine.files.get(group) == filename]
    if len(ids) != 1:
        raise ValueError("The demo requires one unambiguous agreement mapping.")
    return ids[0]


def retrieval_demo():
    result = retrieve_candidates(qid="demo", agreement_id=_demo_id("doc_9042.txt"),
                                 question="material breach 60 days written notice")
    print(json.dumps(summary(result), indent=2))


def evidence_demo():
    """Only print case names, status codes and rank numbers."""
    for name, filename, question in (
        ("notice", "doc_5288.txt", "termination notice"),
        ("mixed", "doc_7080.txt", "termination notice"),
        ("warning", "doc_9042.txt", "material breach 60 days written notice"),
        ("fee", "doc_8596.txt", "fee"),
        ("no_hit", "doc_5288.txt", "zzunfindabletermzz"),
    ):
        result = check_evidence({"qid": name, "agreement_id": _demo_id(filename),
                                 "question": question})
        print(name, result.status, result.reason, "kept", [p["rank"] for p in result.passages],
              "withheld", list(result.withheld_ranks))


def masking_demo():
    """Print routing metadata only. No model call, question or evidence text."""
    for label, filename, question in (
        ("notice", "doc_5288.txt", "termination notice"),
        ("mixed", "doc_7080.txt", "termination notice"),
        ("condition", "doc_3939.txt", "material breach 60 days written notice"),
        ("section", "doc_3244.txt", "confidentiality obligations"),
        ("warning", "doc_9042.txt", "termination notice"),
        ("no_hit", "doc_5288.txt", "zzunfindabletermzz"),
    ):
        context = prepare_context({"qid": label, "agreement_id": _demo_id(filename),
                                   "question": question})
        print(label, context.status, context.reason, "ranks", [p.rank for p in context.passages])


def demo():
    """Exercise both routes without loading the corpus or calling a model."""
    def fictional_handler(*, qid, agreement_id, question):
        return {
            "route": "answer",
            "answer": "The fictional agreement requires thirty days of notice.",
            "citations": [{"file": "doc_0000.txt",
                           "quote": "Either party must give thirty days of written notice."}],
        }

    question = {"qid": "demo-1", "agreement_id": "AGR-0000", "question": "How much notice is required?"}
    blank = {**question, "qid": "demo-2", "question": ""}
    print("Synthetic examples only. No agreement was searched.")
    print(json.dumps(validate_reply(fictional_handler(**request_fields(question))), indent=2))
    print(json.dumps(pipeline(blank), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check the R3 interface or local BM25 retrieval.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="Show two fictional examples")
    mode.add_argument("--retrieval-demo", action="store_true", help="Show ranked source locations only")
    mode.add_argument("--evidence-demo", action="store_true", help="Show eligibility and ranks only")
    mode.add_argument("--masking-demo", action="store_true", help="Show local masking routes only")
    mode.add_argument("--extractive-demo", action="store_true", help="Write local development predictions")
    mode.add_argument("--questions", type=Path, help="Question-only JSONL input for local predictions")
    args = parser.parse_args()
    if args.extractive_demo or args.questions is not None:
        try:
            batch_cli(args.questions)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            parser.exit(1, f"Batch stopped ({type(exc).__name__}). Check inputs and local index. "
                           "No new predictions published.\n")
    elif args.demo:
        demo()
    elif args.evidence_demo:
        evidence_demo()
    elif args.masking_demo:
        masking_demo()
    else:
        retrieval_demo()
