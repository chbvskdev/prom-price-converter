"""Command line interface."""

import argparse
import csv
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from .model import validate
from .readers import mapping, read_rows
from .writers import prom_csv, prom_xml


def save(path: Path, content: bytes):
    # Exclusive creation protects source files, including aliases and hard links.
    file = path.open("xb")
    try:
        with file:
            file.write(content)
    except OSError:
        path.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="promprice",
        description="Validate a supplier price list or create a new Prom.ua import file.",
    )
    parser.add_argument("source", type=Path, help="UTF-8 supplier CSV or flat XML")
    parser.add_argument("output", nargs="?", type=Path, help="new .csv or .xml (YML) file")
    parser.add_argument("--check", action="store_true", help="validate only, write nothing")
    parser.add_argument("--map", type=Path, metavar="FILE", help="JSON field mapping")
    separators = {"comma": ",", "semicolon": ";", "tab": "\t"}
    parser.add_argument("--delimiter", choices=separators, help="override CSV input delimiter")
    args = parser.parse_args(argv)
    if args.check == bool(args.output):
        parser.error("choose either an output file or --check")
    try:
        products = validate(
            read_rows(args.source, mapping(args.map), separators.get(args.delimiter))
        )
        if args.output:
            writer = {".csv": prom_csv, ".xml": prom_xml}.get(args.output.suffix.lower())
            if not writer:
                raise ValueError("output must end in .csv or .xml")
            save(args.output, writer(products))
        groups = len({p.category_id for p in products})
        count = len(products)
        print(
            f"{count} {'product' if count == 1 else 'products'}, {groups} {'category' if groups == 1 else 'categories'}, "
            f"{sum(p.stock == 0 for p in products)} out of stock"
        )
        return 0
    except (ValueError, OSError, csv.Error, ET.ParseError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
