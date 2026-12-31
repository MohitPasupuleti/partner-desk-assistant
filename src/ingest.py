"""Day 1 physical inspection. Run python src/ingest.py from the repository."""

# 1. Paths and expected export formats
import csv
import hashlib
import statistics
import zipfile
import zlib
from collections import Counter, defaultdict
from io import BytesIO, StringIO
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
ZIP_PATH = ROOT / "handover/partner_desk_handover.zip"
REPORT = ROOT / "results/physical_inspection.csv"
SMALL_FILE_BYTES = 1000
CSV_HEADERS = {
    "register": "AGR_ID PARTY_A PARTY_B AGR_TYPE AGR_DATE GOV_LAW ANNUAL_VALUE_INR_LAKH "
                "OWNER OWNER_EMAIL OWNER_PHONE FILE_REF REMARKS".split(),
    "finance": "TXN_ID POSTING_DATE AGR_REF PARTY NARRATION AMOUNT CURRENCY DR_CR "
               "BENEFICIARY_ACCOUNT BANK_CODE PAYMENT_REF ENTERED_BY".split(),
}


# 2. Inspect text and CSV structure without exporting source values.
WINDOWS_1252_FILES = {
    "partner_desk_handover/contracts/doc_3322.txt",
    "partner_desk_handover/contracts/doc_7384.txt",
    "partner_desk_handover/contracts/doc_7951.txt",
    "partner_desk_handover/register/agreement_register_export.csv",
}


def decode_text(content, file_path=""):
    # Use the byte order mark first. Only the reviewed paths get Windows-1252, so a new encoding
    # error stays visible.
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16", content.decode("utf-16")
    if content.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", content.decode("utf-8-sig")
    if file_path in WINDOWS_1252_FILES:
        return "windows-1252", content.decode("windows-1252")
    return "utf-8", content.decode("utf-8")


def check_csv(text, row):
    # The register starts with a report title. Find the header before counting records or reporting
    # line numbers.
    lines = text.splitlines()
    if not lines:
        row["issues"].append("missing header")
        return
    expected = CSV_HEADERS.get(row["file_family"])
    start = 0
    if expected:
        for index, line in enumerate(lines):
            if line.startswith(expected[0]):
                start = index
                break
    if start:
        row["issues"].append(f"{start} lines before header")
    delimiter = max([",", ";", "\t", "|"], key=lines[start].count)
    row["delimiter"] = "tab" if delimiter == "\t" else delimiter
    row["header_line"] = start + 1
    if delimiter != ",":
        row["issues"].append("non-comma delimiter")

    stream = StringIO(text, newline="")
    for _ in range(start):
        stream.readline()
    reader = csv.reader(stream, delimiter=delimiter, strict=True)
    row["valid_rows"] = 0
    row["invalid_rows"] = 0
    try:
        header = [field.strip() for field in next(reader)]
        row["columns"] = len(header)
        if len(header) < 2 or not all(header) or len(set(header)) != len(header):
            row["issues"].append("missing or duplicate header fields")
            return
        if expected and header != expected:
            row["issues"].append("unexpected CSV header")
            return
        footer_line = 0
        for fields in reader:
            line_number = start + reader.line_num
            if footer_line and any(field.strip() for field in fields):
                # The marker was not the last row, so it damaged the table. Count it as a bad row.
                row["issues"][footer_issue] = f"line {footer_line}: report marker inside the data"
                row["invalid_rows"] += 1
                footer_line = 0
            if len(fields) == 1 and "END OF REPORT" in fields[0].upper():
                row["issues"].append(f"line {line_number}: report footer skipped")
                footer_line, footer_issue = line_number, len(row["issues"]) - 1
                continue
            if not any(field.strip() for field in fields):
                issue = "empty row"
            elif len(fields) != len(header):
                issue = f"field count {len(fields)}, expected {len(header)}"
            else:
                row["valid_rows"] += 1
                continue
            row["invalid_rows"] += 1
            row["issues"].append(f"line {start + reader.line_num}: {issue}")
    except csv.Error:
        row["invalid_rows"] += 1
        row["issues"].append(f"CSV parsing stopped at line {start + reader.line_num}")
        return
    row["format_status"] = "WARNING" if row["invalid_rows"] else "PASS"


def check_format(content, row):
    issues = row["issues"]
    extension = row["extension"]
    if not content:
        issues.append("empty file")
        row["format_status"] = "FAIL"
        return
    if len(content) < SMALL_FILE_BYTES:
        issues.append(f"under {SMALL_FILE_BYTES} bytes")
    name = PurePosixPath(row["file_path"]).name
    if name == "Thumbs.db" or name.startswith("~$"):
        issues.append("system or temporary filename")
        return
    if extension == ".zip":
        row["format_status"] = "PASS"
        return
    if extension not in {".txt", ".md", ".csv"}:
        issues.append("unrecognised format")
        row["format_status"] = "UNKNOWN"
        return
    row["format_status"] = "FAIL"
    if zipfile.is_zipfile(BytesIO(content)):
        issues.append("ZIP content with text extension")
        return
    try:
        encoding, text = decode_text(content, row["file_path"])
    except UnicodeDecodeError as error:
        row["encoding"] = "UNKNOWN"
        row["format_status"] = "WARNING"
        issues.append(f"{error.encoding} failed at byte offset {error.start}")
        return
    row["encoding"] = encoding
    if "\x00" in text:
        issues.append("unexpected null bytes")
        return
    if "\ufffd" in text:
        issues.append("replacement character")
    if extension == ".csv":
        check_csv(text, row)
    else:
        row["format_status"] = "PASS"


# 3. Read each member fully so zipfile verifies its CRC. Keep nested paths.
def inspect_archive(archive, rows, prefix="", family="", visit=None):
    # Keep the full path through nested ZIPs. That tells us exactly which copy of a file we
    # inspected.
    for entry in archive.infolist():
        if entry.is_dir():
            continue
        path = PurePosixPath(entry.filename)
        row = {
            "file_path": prefix + entry.filename,
            "file_family": family or (path.parts[1] if len(path.parts) > 2 else "root"),
            "extension": path.suffix.lower(),
            "size_bytes": entry.file_size,
            "nested_archive": bool(prefix),
            "readable": False, "crc_status": "UNKNOWN", "sha256": "",
            "encoding": "N/A", "format_status": "N/A",
            "header_line": "", "delimiter": "", "columns": "",
            "valid_rows": "", "invalid_rows": "", "issues": [],
        }
        rows.append(row)
        try:
            content = archive.read(entry)
            row["readable"] = True
            row["crc_status"] = "PASS"
            row["sha256"] = hashlib.sha256(content).hexdigest()
            check_format(content, row)
            if row["extension"] == ".zip":
                print(f"  Opening nested ZIP in memory: {entry.filename}")
                with zipfile.ZipFile(BytesIO(content)) as nested:
                    inspect_archive(nested, rows, row["file_path"] + "!/", row["file_family"], visit)
            elif visit is not None:
                visit(row, content)
        except (OSError, EOFError, RuntimeError, zipfile.BadZipFile, zlib.error) as error:
            if "Bad CRC" in str(error):
                row["crc_status"] = "FAIL"
            row["format_status"] = "FAIL"
            row["issues"].append(f"archive error: {error}")


# 4. Compare sizes within each family and extension, excluding empty files and artefacts.
def flag_size_outliers(rows):
    # A short email can be complete. File size tells us where to look, not what to discard.
    groups = defaultdict(list)
    for row in rows:
        if row["format_status"] == "PASS" and row["extension"] != ".zip":
            groups[row["file_family"], row["extension"]].append(row)
    for group in groups.values():
        if len(group) < 4:
            continue
        sizes = [row["size_bytes"] for row in group]
        q1, _, q3 = statistics.quantiles(sizes, method="inclusive")
        margin = 1.5 * (q3 - q1)
        for row in group:
            if not q1 - margin <= row["size_bytes"] <= q3 + margin:
                row["issues"].append("size outside IQR fences")


# 5. Summarise the checks using metadata only. Keep source text out of the log.
def print_inspection(rows):
    nested = sum(row["nested_archive"] for row in rows)
    print(f"\nL1.03  Inventory: {len(rows) - nested} outer + {nested} nested = {len(rows)} entries")
    for field in ("file_family", "extension"):
        counts = Counter(row[field] for row in rows)
        print(f"  {field}: " + ", ".join(f"{key} {count}" for key, count in counts.items()))

    readable = sum(row["readable"] for row in rows)
    crc_passes = sum(row["crc_status"] == "PASS" for row in rows)
    print(f"\nL1.04  Full reads: {readable}/{len(rows)} entries, including ZIP containers")
    print(f"L1.05  CRC checks passed: {crc_passes}/{len(rows)}")
    print("  A successful read can still return an empty file.")
    empty = sum(row["size_bytes"] == 0 for row in rows)
    small = sum(0 < row["size_bytes"] < SMALL_FILE_BYTES for row in rows)
    outliers = sum("size outside IQR fences" in row["issues"] for row in rows)
    print(f"L1.06  Empty files: {empty}")
    print(f"L1.07  Nonempty files below {SMALL_FILE_BYTES} bytes: {small}")
    print(f"  Size outliers within comparable groups of 4 or more files: {outliers}")
    hashes = sum(bool(row["sha256"]) for row in rows)
    print(f"L1.08  SHA-256 fingerprints recorded: {hashes}/{len(rows)}")

    print("\nL1.09  Format checks: ZIP structure, text decoding, nulls and CSV schema")
    print("  Format results:", dict(Counter(row["format_status"] for row in rows)))
    print("L1.10  Encoding observations:", dict(Counter(row["encoding"] for row in rows)))
    print("  Windows-1252 is assigned by source path. UNKNOWN means strict decoding failed.")
    print("L1.11  CSV structure: headers, delimiters, quoting and field counts")
    for row in rows:
        if row["extension"] != ".csv":
            continue
        print(f"  {row['file_family']} ({row['format_status']})")
        if row["header_line"]:
            print(f"    Header line {row['header_line']}, delimiter {row['delimiter']!r}, "
                  f"{row['columns']} columns")
            print(f"    Valid rows: {row['valid_rows']}, invalid rows seen: {row['invalid_rows']}")
    artefacts = sum("system or temporary filename" in row["issues"] for row in rows)
    print(f"L1.12  System or temporary filenames flagged: {artefacts}")

    print("\nOverall file status:", dict(Counter(row["status"] for row in rows)))
    print("Review flags and failures by source path:")
    for row in rows:
        if row["issues"]:
            print(f"  {row['status']}  {row['file_path']}  {row['issues']}")


# 6. Run the inspection and save one report row per archive member.
def main():
    print(f"L1.01  Checking source file: {ZIP_PATH.relative_to(ROOT)}")
    if not ZIP_PATH.is_file():
        raise SystemExit(f"Missing archive: {ZIP_PATH}")
    rows = []
    try:
        with zipfile.ZipFile(ZIP_PATH) as archive:
            print("L1.02  ZIP opened. Reading each file and inspecting nested ZIPs.")
            inspect_archive(archive, rows)
    except (OSError, zipfile.BadZipFile) as error:
        raise SystemExit(f"Cannot open {ZIP_PATH}: {error}") from error
    if not rows:
        raise SystemExit("Archive contains no files")

    flag_size_outliers(rows)
    for row in rows:
        row["status"] = row["format_status"]
        if row["issues"] and row["status"] in {"PASS", "N/A"}:
            row["status"] = "WARNING"
        row["issues"] = " | ".join(row["issues"])

    REPORT.parent.mkdir(exist_ok=True)
    with REPORT.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    print_inspection(rows)
    read_count = sum(row["readable"] for row in rows)
    print(f"Files read (including nested ZIP containers): {read_count}")
    print(f"Report: {REPORT.relative_to(ROOT)}")
    if read_count != len(rows) or any(
        row["extension"] == ".zip" and row["format_status"] == "FAIL" for row in rows
    ):
        raise SystemExit("Archive inspection incomplete")


if __name__ == "__main__":
    main()
