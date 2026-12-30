"""Look for private values in everything we would publish. Run: python src/check_privacy.py [saved terminal output ...]

check_no_leak() in inspect_logical.py covers register and ledger values in results/*.csv. This script goes
further: all supplied text (contracts, mails, notes, register, ledger) against reports, documents, source,
tests, the decision journal and any saved terminal output. Only file names and counts are printed, never a value.
"""

import contextlib
import io
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

from ingest import ROOT, ZIP_PATH, decode_text, inspect_archive
from inspect_logical import FREE_TEXT, SENSITIVE, load_sources, section, show

EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
PHONE = re.compile(r"(?<![\w./\-])\+?\(?\d[\d ()\-.]{8,16}\d(?![\w/\-])")
SIGNED_NAME = re.compile(r"/s/[ \t]*([A-Z][A-Za-z.\-']+(?:[ \t]+[A-Z][A-Za-z.\-']*){1,3})")
ALLOWED = {"partner desk"}  # the name of the product, also the name of a mailbox
TEXT_FILES = (".csv", ".md", ".py", ".txt", ".json", ".jsonl", ".yml", ".yaml", ".html")
FOLDERS = ("results", "docs", "src", "tests", "golden", "logs", "ai", "video", "data", ".github")


def private_values(archive_texts, tables):
    """{kind: values in lower case}. Names come from register and ledger cells, mail headers and signature marks."""
    found = {"register and ledger": set(), "one-word cell": set(), "email": set(), "phone": set(), "signature name": set(), "mail or note name": set()}
    for records in tables.values():
        for _, record in records:
            for column in SENSITIVE + FREE_TEXT:
                value = " ".join((record.get(column) or "").split())
                if 3 <= len(value) < 5 and column in ("PARTY_A", "PARTY_B", "PARTY", "OWNER"):
                    found["one-word cell"].add(value)
                elif value.isalpha() and len(value) >= 5:
                    found["one-word cell"].add(value)  # may equal an ordinary word, so its capitals must match
                elif len(value) >= 5:
                    found["register and ledger"].add(value.casefold())
    for family, text in archive_texts:
        for value in EMAIL.findall(text):
            found["email"].add(value.casefold())
            name = re.sub(r"[._\-+\d]+", " ", value.split("@")[0]).strip().casefold()
            if family != "contracts" and " " in name:
                found["mail or note name"].add(name)
        found["phone"] |= {digits for value in PHONE.findall(text) if 10 <= len(digits := re.sub(r"\D", "", value)) <= 13}
        for value in SIGNED_NAME.findall(text):
            name = re.split(r"\s(?:Title|Name|Date|By|Its|Printed|Signature)\b", value)[0]  # the next label is not part of the name
            if len(name.split()) > 1:
                found["signature name"].add(" ".join(name.split()).casefold())
        if family in ("mail", "root"):
            for value in re.findall(r"(?m)^(?:From|To|Cc|Prepared by|Contact):[ \t]*\"?([A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+)+)", text):
                found["mail or note name"].add(" ".join(value.split()).casefold())
    found["mail or note name"] -= ALLOWED
    return found


def leaks(text, private):
    """Kinds of private value found in one text. Returns counts, never the values."""
    text = re.sub(r"(?m)^[ \t]*(?:>[ \t]?)+", "", text).replace('""', '"').replace('\\"', '"')  # quoted mail, CSV and JSON quotes
    text = " ".join(text.split())  # a value may run over a line break
    folded = text.casefold()
    digits = {re.sub(r"\D", "", value)[-10:] for value in PHONE.findall(text)}  # with or without the leading 0 or 91
    joined = re.sub(r"(?<=\d)[ \-](?=\d)", "", text)  # an account number may be written in groups
    counts = {}
    for kind, values in private.items():
        if kind == "phone":
            hits = len({value[-10:] for value in values} & digits)
        else:
            # A single word may also be ordinary prose. Keep its original case to reduce false alarms.
            place = text if kind == "one-word cell" else folded
            hits = sum(value in place and bool(re.search(rf"(?<!\w){re.escape(value)}(?!\w)", place))
                       or value.isdigit() and len(value) >= 9 and value in joined for value in values)
        if hits:
            counts[kind] = hits
    return counts


def given_files():
    """Files named on the command line. A wrong path must not look like a clean result."""
    paths = [Path(name) for name in sys.argv[1:] if name != "--published-only"]
    if lost := [path.name for path in paths if not path.is_file()]:
        raise SystemExit(f"Not found, so not checked: {', '.join(lost)}")
    return paths


def main():
    # Build the list of values in memory. Print only the type of match and the file that needs
    # review.
    extra, texts = given_files(), []

    def collect(row, content):
        if row["extension"] in (".txt", ".md", ".csv", ".eml") and row["encoding"] not in ("", "UNKNOWN"):
            family = row["file_family"] if "/" in row["file_path"].split("/", 1)[-1] else "root"
            if "Thumbs" not in row["file_path"] and not PurePosixPath(row["file_path"]).name.startswith("~$"):
                texts.append((family, decode_text(content, row["file_path"])[1] or ""))

    with zipfile.ZipFile(ZIP_PATH) as archive, contextlib.redirect_stdout(io.StringIO()):
        inspect_archive(archive, [], visit=collect)
    private = private_values(texts, load_sources()[1])
    section("PRIVACY", "PRIVATE VALUES IN PUBLISHED FILES", "A report in Git cannot be taken back.")
    show("Supplied text files used as the source of private values", len(texts))
    for kind, values in private.items():
        show(f"Values looked for, {kind}", len(values))
    paths = [path for folder in FOLDERS for path in sorted((ROOT / folder).rglob("*"))
             if path.suffix in TEXT_FILES]
    if "--published-only" in sys.argv:
        # The clean texts are private inputs. Still check the manifest and all sidecars.
        local = ROOT / "data/clean/contracts"
        ignored = (ROOT / ".gitignore").read_text().splitlines()
        if "data/clean/" not in ignored or local.is_symlink():
            raise SystemExit("Check local corpus isolation first")
        public = [p for p in paths if not (p.parent == local and re.fullmatch(r"doc_\d+\.txt", p.name) and not p.is_symlink())]
        show("Local agreement texts outside publication scope", len(paths) - len(public))
        paths = public
    paths += extra + [path for path in (ROOT.parent / "DECISION_JOURNAL.md", ROOT / "README.md") if path.is_file()]
    bad = {path.name: found for path in paths if (found := leaks(path.read_text(encoding="utf-8", errors="replace"), private))}
    show("Files scanned", len(paths))
    for name, found in bad.items():
        show(f"FOUND in {name}", found)
    print("Limits: charts are pictures and were not scanned. A name without an email, signature mark or register cell is not known here, "
          "and a surname alone, a name joined by hyphens, a short name in other capitals or an account number split by dots, slashes or commas is not found. "
          "Amounts and codes shorter than five characters are not searched, they occur by chance.")
    if bad:
        raise SystemExit("Private values found; do not commit")
    show("Private values found", 0)


if __name__ == "__main__":
    main()
