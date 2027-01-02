"""Local rank fusion for one or more already-scoped candidate lists. No model calls."""
from copy import deepcopy


def fuse(bm25, dense, *, group, filename, k=60, top_k=3):
    return fuse_many((bm25, dense), group=group, filename=filename, k=k, top_k=top_k)


def fuse_many(batches, *, group, filename, k=60, top_k=3):
    """Pass the group and filename from the trusted resolver. Use 1-based ranks."""
    if not group or not filename or any(type(x) is not int or x < 1 for x in (k, top_k)):
        raise ValueError("Expected positive limits and a resolved source")
    batches = tuple(batches)
    if not batches:
        raise ValueError("No candidate lists")
    bm25 = batches[0]
    for field in ("qid", "agreement_id"):
        if not bm25.get(field) or any(bm25[field] != b.get(field) for b in batches):
            raise ValueError("Different requests")
    if (bm25.get("warnings") not in ([], ["REGISTER_DIFFERS"])
            or any(b.get("warnings") != bm25["warnings"] for b in batches)):
        raise ValueError("Unverified warning")
    scores, sources = {}, {}
    for batch in batches:
        if batch.get("scope") != "LOCAL_ONLY" or batch.get("external_model_allowed") is not False:
            raise ValueError("Unverified scope")
        if batch.get("status") not in ("retrieved", "no_match"):
            raise ValueError("Blocked source. Do not fall back to the other retriever.")
        hits = batch["passages"]
        if not isinstance(hits, list) or bool(hits) != (batch["status"] == "retrieved"):
            raise ValueError("Inconsistent result")
        seen = set()
        for rank, hit in enumerate(hits, 1):
            cid = hit["chunk_id"]
            if (not cid or cid in seen or hit["rank"] != rank or hit["agreement_group"] != group
                    or hit["file"] != filename or hit["scope"] != "LOCAL_ONLY"
                    or hit["external_model_allowed"] is not False
                    or hit["restrictions"]["status"] != "INCLUDE_WITH_RESTRICTIONS"):
                raise ValueError("Invalid candidate or source")
            seen.add(cid)
            source = {a: b for a, b in hit.items() if a not in ("rank", "score")}
            if sources.setdefault(cid, source) != source:
                raise ValueError("Conflicting versions of one chunk")
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    ordered = sorted(scores, key=lambda cid: (-scores[cid], cid))[:top_k]
    passages = [dict(deepcopy(sources[cid]), rank=i, score=scores[cid])
                for i, cid in enumerate(ordered, 1)]
    return dict(qid=bm25["qid"], agreement_id=bm25["agreement_id"],
                status="retrieved" if passages else "no_match",
                reason=None if passages else "no_candidates", passages=passages,
                warnings=list(bm25["warnings"]), scope="LOCAL_ONLY", external_model_allowed=False)
