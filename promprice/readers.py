"""Read UTF-8 supplier files. A mapping renames fields without executing code."""

import csv
import io
import json
import re
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree as ET

from .model import FIELDS, REQUIRED


def unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate mapping key: {key}")
        result[key] = value
    return result


def mapping(path: Path | None) -> dict[str, str]:
    names: dict[str, str] = {}
    if path:
        custom = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
        if not isinstance(custom, dict) or not custom:
            raise ValueError("mapping must be a nonempty JSON object")
        for key, value in custom.items():
            if key not in FIELDS or not isinstance(value, str) or not value.strip():
                raise ValueError(f"invalid mapping for {key!r}")
            names[key] = value.strip()
        if len({names.get(k, k) for k in FIELDS}) != len(FIELDS):
            raise ValueError("two fields mapped to the same source")
    return names


def csv_rows(text: str, delimiter: str | None) -> Iterator[tuple[str, dict[str, str]]]:
    stream = io.StringIO(text, newline="")
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(stream.readline(), delimiters=",;\t").delimiter
        except csv.Error as exc:
            raise ValueError("cannot detect delimiter; use --delimiter") from exc
        stream.seek(0)
    reader = csv.reader(stream, delimiter=delimiter, strict=True)
    header = [h.strip() for h in next(reader, [])]
    if not header or not all(header) or len(header) != len(set(header)):
        raise ValueError("missing or duplicate CSV column names")
    for row in reader:
        if not row:
            continue
        if len(row) != len(header):
            raise ValueError(
                f"line {reader.line_num}: expected {len(header)} columns, got {len(row)}"
            )
        yield f"line {reader.line_num}", dict(zip(header, row, strict=True))


def xml_rows(text: str) -> Iterator[tuple[str, dict[str, str]]]:
    if "<!DOCTYPE" in text or "\0" in text:
        raise ValueError("DTD and non-UTF-8 XML are not supported")
    if re.match(r"""^\s*<\?xml\b[^?]*encoding\s*=\s*["'](?!utf-?8["'])""", text, re.I):
        raise ValueError("expected UTF-8 XML declaration")
    root = ET.fromstring(text)
    if root.tag not in ("catalog", "products"):
        raise ValueError("expected <catalog> or <products> root")
    for i, item in enumerate(root, 1):
        if item.tag not in ("product", "item"):
            raise ValueError(f"expected product or item at position {i}")
        row = dict(item.attrib)
        for child in item:
            if len(child) or child.tag in row or child.attrib:
                raise ValueError(f"item {i}: nested or ambiguous field {child.tag}")
            row[child.tag] = child.text or ""
        yield f"item {i}", row


def read_rows(
    source: Path, names: dict[str, str], delimiter: str | None = None
) -> Iterator[tuple[str, dict[str, str]]]:
    suffix = source.suffix.lower()
    if suffix not in (".xml", ".csv"):
        raise ValueError("input must be .csv or .xml")
    if suffix == ".xml" and delimiter:
        raise ValueError("--delimiter only applies to CSV")
    with source.open("rb") as f:
        data = f.read(16 * 1024 * 1024 + 1)
    if len(data) > 16 * 1024 * 1024:
        raise ValueError("input exceeds 16 MiB")
    text = data.decode("utf-8-sig")
    rows = csv_rows(text, delimiter) if suffix == ".csv" else xml_rows(text)
    columns = {k: names.get(k, k) for k in FIELDS}
    required = [columns[k] for k in FIELDS if k in REQUIRED or k in names]
    for where, row in rows:
        missing = [col for col in required if col not in row]
        if missing:
            raise ValueError(f"{where}: missing fields: " + ", ".join(missing))
        yield where, {key: row.get(column, "") for key, column in columns.items()}
