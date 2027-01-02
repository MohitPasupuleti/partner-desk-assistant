
from src.accept import verify_quote


SOURCE = (
    "Either Party may terminate this Agreement, "
    "without cause, by giving two years written notice."
)


def test_valid_quote():
    result = verify_quote(
        "Either Party may terminate this Agreement",
        SOURCE,
        "doc_2200.txt",
        "doc_2200.txt",
    )
    assert result["valid"] is True


def test_quote_not_found():
    result = verify_quote(
        "The agreement permits immediate cancellation",
        SOURCE,
        "doc_2200.txt",
        "doc_2200.txt",
    )
    assert result["reason"] == "quote_not_found"


def test_wrong_file():
    result = verify_quote(
        "Either Party may terminate this Agreement",
        SOURCE,
        "doc_1000.txt",
        "doc_2200.txt",
    )
    assert result["reason"] == "wrong_cited_file"


def test_quote_too_short():
    result = verify_quote(
        "Either Party",
        SOURCE,
        "doc_2200.txt",
        "doc_2200.txt",
    )
    assert result["reason"] == "invalid_quote_length"


def test_quote_too_long():
    quote = " ".join(["agreement"] * 121)

    result = verify_quote(
        quote,
        SOURCE,
        "doc_2200.txt",
        "doc_2200.txt",
    )
    assert result["reason"] == "invalid_quote_length"
