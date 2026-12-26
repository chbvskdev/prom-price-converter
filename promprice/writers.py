"""Prom.ua retail exports. No HTTP calls or automatic uploads."""

import csv
import io
from xml.etree import ElementTree as ET

from .model import Product


def prom_csv(products: list[Product]) -> bytes:
    columns = [
        "Код_товару",
        "Назва_позиції",
        "Опис",
        "Тип_товару",
        "Ціна",
        "Валюта",
        "Одиниця_виміру",
        "Наявність",
        "Кількість",
        "Ідентифікатор_товару",
        "Ідентифікатор_групи",
        "Назва_групи",
    ]
    optional = [
        ("name_ua", "Назва_позиції_укр"),
        ("description_ua", "Опис_укр"),
        ("vendor", "Виробник"),
        ("picture", "Посилання_зображення"),
        ("prom_id", "Унікальний_ідентифікатор"),
    ]
    present = [(attr, col) for attr, col in optional if any(getattr(p, attr) for p in products)]
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter=";")
    writer.writerow(columns + [col for _, col in present])
    for p in products:
        writer.writerow(
            [
                p.sku,
                p.name,
                p.description,
                "r",
                f"{p.price:.2f}",
                p.currency,
                "шт.",
                "+" if p.stock else "-",
                p.stock,
                p.id,
                p.category_id,
                p.category,
                *(getattr(p, attr) for attr, _ in present),
            ]
        )
    return stream.getvalue().encode("utf-8-sig")


def prom_xml(products: list[Product]) -> bytes:
    if any(p.prom_id for p in products):
        raise ValueError("prom_id is CSV-only; use CSV to preserve existing Prom identifiers")
    root = ET.Element("yml_catalog")
    shop = ET.SubElement(root, "shop")
    categories = ET.SubElement(shop, "categories")
    for key, name in {p.category_id: p.category for p in products}.items():
        ET.SubElement(categories, "category", id=key).text = name
    offers = ET.SubElement(shop, "offers")
    for p in products:
        offer = ET.SubElement(
            offers, "offer", id=p.id, available="true" if p.stock else "false", selling_type="r"
        )
        fields = {
            "price": f"{p.price:.2f}",
            "currencyId": p.currency,
            "categoryId": p.category_id,
            "picture": p.picture,
            "name": p.name,
            "name_ua": p.name_ua,
            "vendor": p.vendor,
            "vendorCode": p.sku,
            "description": p.description,
            "description_ua": p.description_ua,
            "quantity_in_stock": str(p.stock),
        }
        for key, value in fields.items():
            if value:
                ET.SubElement(offer, key).text = value
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
