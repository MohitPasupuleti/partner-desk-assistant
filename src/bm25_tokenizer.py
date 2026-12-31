"""Shared lexical tokenizer for the BM25 baseline. No external dependencies.

Use tokenize(record["text"]) for indexing and tokenize(question) for search.
The returned tokens are search features only. Cite the unchanged source text.
"""
import re
import unicodedata

TOKENIZER_VERSION = "bm25-v1"

# Order matters: recognize identifiers and dotted numbers before ordinary words.
_TOKEN = re.compile(
    r"\b(?:agr|doc)[-_]\d+\b"     # AGR-1234, doc_9042
    r"|\b\d+(?:\.\d+)+\b"        # section 5.2.1 or decimal 2.5
    r"|\w+(?:'\w+)*"              # words, integers, names such as O'Neil
)
_PUNCTUATION = str.maketrans({
    "’": "'", "‘": "'", "‐": "-", "‑": "-", "–": "-", "—": "-",
    "%": " percent ",
})
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?:\D|$))")
_NEGATIVE_BASES = {"can't": "can", "won't": "will", "shan't": "shall"}


def tokenize(text: str) -> list[str]:
    """Return case-normalized tokens in order, retaining frequency and negation."""
    if not isinstance(text, str):
        raise TypeError("tokenize expects a string")

    normalized = unicodedata.normalize("NFKC", text).casefold().translate(_PUNCTUATION)
    normalized = _THOUSANDS.sub("", normalized)
    tokens = []
    for match in _TOKEN.finditer(normalized):
        word = match.group()
        if word == "cannot":
            tokens.extend(["can", "not"])
        elif word.endswith("n't") and len(word) > 3:
            tokens.extend([_NEGATIVE_BASES.get(word, word[:-3]), "not"])
        else:
            tokens.append(word.removesuffix("'s"))
    return tokens


if __name__ == "__main__":
    # Synthetic example only. Avoid printing private passages or search queries.
    example = "AGR-1234 may NOT terminate unless Section 5.2 allows 60-day notice."
    print(tokenize(example))
