import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"


class ConverterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.csv = self.folder / "result.csv"
        self.xml = self.folder / "result.xml"

    def run_cli(self, *args, expected=0):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "promprice", *args],
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result.stderr if expected else result.stdout

    def test_csv_to_yml(self):
        self.run_cli(EX / "supplier.csv", self.xml)
        root = ET.parse(self.xml).getroot()
        self.assertEqual(root.tag, "yml_catalog")
        self.assertEqual(len(root.findall("shop/categories/category")), 2)
        offers = root.findall("shop/offers/offer")
        self.assertEqual([o.get("id") for o in offers], ["7001", "7002", "7003"])
        self.assertEqual([o.get("available") for o in offers], ["true", "false", "true"])
        self.assertEqual(offers[0].findtext("vendorCode"), "00042")
        self.assertEqual(offers[0].findtext("vendor"), "Paper & Ink")
        self.assertEqual(offers[1].findtext("quantity_in_stock"), "0")
        self.assertEqual(offers[1].findtext("categoryId"), "10")
        self.assertEqual(offers[2].findtext("price"), "205.90")

    def test_xml_to_csv(self):
        self.run_cli(EX / "supplier.xml", self.csv)
        with self.csv.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f, delimiter=";"))
        self.assertEqual([r["Наявність"] for r in rows], ["+", "-", "+"])
        self.assertEqual(rows[0]["Ідентифікатор_товару"], "7001")
        self.assertEqual(rows[0]["Ціна"], "129.50")
        self.assertEqual(rows[0]["Код_товару"], "00042")
        self.assertEqual(rows[0]["Опис_укр"], "80 аркушів; папір у клітинку.")
        self.assertEqual(rows[1]["Назва_позиції_укр"], "Ручка синя")
        self.assertEqual(rows[1]["Тип_товару"], "r")

    def test_mapping(self):
        self.run_cli(EX / "custom.csv", self.xml, "--map", EX / "fields.json")
        offer = ET.parse(self.xml).find("shop/offers/offer")
        assert offer is not None
        self.assertEqual(offer.get("id"), "ABC-01")
        self.assertEqual(offer.findtext("currencyId"), "UAH")
        self.assertEqual(offer.findtext("name"), "Крафтовий пакет")

    def test_all_errors_no_partial_file(self):
        errors = self.run_cli(EX / "invalid.csv", self.csv, expected=1)
        for reason in ["duplicate sku", "price", "stock"]:
            self.assertIn(reason, errors)
        self.assertFalse(self.csv.exists())

    def test_validate_only(self):
        message = self.run_cli(EX / "supplier.csv", "--check")
        self.assertIn("3 products", message)
        self.assertIn("1 out of stock", message)

    def test_never_overwrite(self):
        self.csv.write_bytes(b"mine")
        self.run_cli(EX / "supplier.xml", self.csv, expected=1)
        self.assertEqual(self.csv.read_bytes(), b"mine")

    def test_input_unchanged(self):
        data = (EX / "supplier.csv").read_bytes()
        self.csv.write_bytes(data)
        self.run_cli(self.csv, self.csv, expected=1)
        self.assertEqual(self.csv.read_bytes(), data)

    def test_invalid_xml(self):
        for content in [
            "<catalog>",
            '<!DOCTYPE catalog [<!ENTITY a "abc">]><catalog/>',
            "<catalog/>",
        ]:
            self.xml.write_text(content, encoding="utf8")
            self.run_cli(self.xml, self.csv, expected=1)
            self.assertFalse(self.csv.exists())

    def test_cli_usage(self):
        self.run_cli(EX / "supplier.csv", expected=2)
        self.run_cli(EX / "supplier.csv", self.csv, "--check", expected=2)

    def test_unrecognized_format(self):
        self.run_cli(EX / "supplier.csv", self.folder / "out.xlsx", expected=1)
        self.assertFalse(any(self.folder.iterdir()))
