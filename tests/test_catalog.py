import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

from promprice.model import Product, validate
from promprice.readers import csv_rows, mapping, read_rows, xml_rows
from promprice.writers import prom_csv, prom_xml

EX = Path(__file__).resolve().parents[1] / "examples"
VALID = dict(
    sku="001",
    name="Чашка",
    description="Для чаю",
    price="5.5",
    stock="3",
    category_id="1",
    category="Посуд",
)


class CatalogTests(unittest.TestCase):
    def test_reference_files(self):
        for source in ("supplier.csv", "supplier.xml"):
            items = validate(read_rows(EX / source, mapping(None)))
            for ext, writer in [("csv", prom_csv), ("xml", prom_xml)]:
                with self.subTest(source=source, ext=ext):
                    self.assertEqual(
                        writer(items), (EX / "expected" / f"prom.{ext}").read_bytes()
                    )

    def test_custom_reference(self):
        items = validate(read_rows(EX / "custom.csv", mapping(EX / "fields.json")))
        self.assertEqual(prom_xml(items), (EX / "expected/custom.xml").read_bytes())

    def test_mapping_currency_typo(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Path(folder) / "fields.json"
            settings.write_text('{"currency":"curency"}', encoding="utf8")
            with self.assertRaisesRegex(ValueError, "curency"):
                list(read_rows(EX / "supplier.csv", mapping(settings)))

    def test_bad_mapping(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Path(folder) / "fields.json"
            for config in (
                '{"cost":"Price"}',
                '{"name":"stock"}',
                '{"sku":3}',
                "[]",
                '{"sku":"a","sku":"b"}',
            ):
                with self.subTest(config=config), self.assertRaises(ValueError):
                    settings.write_text(config, encoding="utf8")
                    mapping(settings)

    def test_money(self):
        for value in ["0,01", "9999999999", "01.20"]:
            self.assertEqual(
                Product.parse(VALID | {"price": value}).price, Decimal(value.replace(",", "."))
            )

    def test_invalid_values(self):
        for key, values in {
            "sku": ["", "=A1", "x" * 26, "A!"],
            "id": ["a\nb", "=foo"],
            "stock": ["1.5", "-1", "1_000"],
            "price": ["1.125", "0", "9999999999.01", "1e2", "NaN", "inf", "-4"],
            "name": [" +SUM(2)", "x" * 111],
            "vendor": ["@test"],
            "description": [" ", "test\x00"],
            "currency": ["RUB"],
            "prom_id": ["x"],
            "category_id": ["0", "1.2"],
            "picture": ["file:///c:/temp", "https://user:abc@example.org/a", "https://x:bad/a"],
            "name_ua": ["Лише назва"],
            "description_ua": ["Лише опис"],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    Product.parse(VALID | {key: value})

    def test_duplicates_and_groups(self):
        for extra in ({"sku": " 001 "}, {"id": "1"}, {"prom_id": "123"}, {"category": "Інше"}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                validate(
                    [
                        ("a", VALID | {"id": "1", "prom_id": "123"}),
                        ("b", VALID | {"sku": "2"} | extra),
                    ]
                )

    def test_leading_zeroes(self):
        a, b = validate([("a", VALID), ("b", VALID | {"sku": "1"})])
        self.assertEqual((a.id, b.id), ("001", "1"))

    def test_csv_prom_identifier(self):
        p = Product.parse(VALID | {"prom_id": "12345"})
        self.assertIn("Унікальний_ідентифікатор", prom_csv([p]).decode())
        self.assertIn(b"12345", prom_csv([p]))
        with self.assertRaisesRegex(ValueError, "prom_id"):
            prom_xml([p])

    def test_escaping_and_currency(self):
        url = "https://example.org/item?a=b&c=d"
        p = Product.parse(VALID | {"currency": "eur", "picture": url, "name": "A & B"})
        root = ET.fromstring(prom_xml([p]))
        self.assertEqual(root.findtext(".//picture"), url)
        self.assertEqual(root.findtext(".//name"), "A & B")
        self.assertEqual(root.findtext(".//currencyId"), "EUR")

    def test_tab_bom_multiline(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "DATA.CSV"
            src.write_text(
                'sku\tname\tdescription\tprice\tstock\tcategory_id\tcategory\n01\tA\t"B\nC"\t2,50\t0\t8\tD\n',
                encoding="utf-8-sig",
            )
            items = validate(read_rows(src, mapping(None)))
            self.assertEqual(items[0].description, "B\nC")
            self.assertEqual(items[0].price, Decimal("2.50"))

    def test_malformed_csv(self):
        for text in ["sku,sku\nA,B", "sku,\n1,2", "sku,price\n1", "sku,price\n1,2,3"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                list(csv_rows(text, ","))

    def test_ambiguous_xml(self):
        for text in [
            '<item sku="a"><sku>b</sku></item>',
            "<product><x><y/></x></product>",
            "<offer/>",
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                list(xml_rows("<catalog>" + text + "</catalog>"))

    def test_xml_declaration(self):
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            list(xml_rows('<?xml version="1.0" encoding="windows-1251"?><catalog/>'))
