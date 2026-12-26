"""One retail catalog, shared by all input and output formats."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlsplit

REQUIRED = ("sku", "name", "description", "price", "stock", "category_id", "category")
OPTIONAL = ("id", "currency", "vendor", "picture", "name_ua", "description_ua", "prom_id")
FIELDS = REQUIRED + OPTIONAL
SKU = re.compile(r"[0-9A-Za-zА-Яа-яЁёІіЇїЄєҐґ_./ -]{1,25}")
INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
LIMITS = {
    "id": 255,
    "name": 110,
    "description": 12160,
    "name_ua": 130,
    "description_ua": 12160,
    "category": 100,
    "vendor": 255,
}


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    description: str
    price: Decimal
    stock: int
    category_id: str
    category: str
    id: str
    currency: str
    name_ua: str
    description_ua: str
    vendor: str
    picture: str
    prom_id: str

    @classmethod
    def parse(cls, raw: dict[str, str]):
        values = {
            k: raw.get(k, "").replace("\r\n", "\n").replace("\r", "\n").strip() for k in FIELDS
        }
        for key in REQUIRED:
            if not values[key]:
                raise ValueError(f"{key}: required")
        values["id"] = values["id"] or values["sku"]
        for k, value in values.items():
            if INVALID_XML.search(value) or value.startswith(("=", "+", "-", "@", "\ufeff")):
                raise ValueError(f"{k}: unsafe text or invalid sign")
            if k in LIMITS and len(value) > LIMITS[k]:
                raise ValueError(f"{k}: maximum {LIMITS[k]} characters")
        if not SKU.fullmatch(values["sku"]):
            raise ValueError("sku: invalid characters or longer than 25")
        if not re.fullmatch(r"[\w./ -]+", values["id"]):
            raise ValueError("id: invalid identifier")
        for k in ("category_id", "prom_id"):
            if values[k] and not re.fullmatch("[1-9][0-9]*", values[k]):
                raise ValueError(f"{k}: expected positive numeric ID")
        if bool(values["name_ua"]) != bool(values["description_ua"]):
            raise ValueError("name_ua and description_ua must be provided together")
        price = values["price"].replace(",", ".")
        if not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", price) or not Decimal(
            "0.01"
        ) <= Decimal(price) <= Decimal("9999999999"):
            raise ValueError("price: expected 0.01..9999999999, up to two decimal places")
        if not re.fullmatch("[0-9]{1,10}", values["stock"]):
            raise ValueError("stock: expected a nonnegative integer (up to 10 digits)")
        currency = (values["currency"] or "UAH").upper()
        if currency not in {"UAH", "USD", "EUR"}:
            raise ValueError("currency: expected UAH, USD or EUR")
        picture = values["picture"]
        if picture:
            url = urlsplit(picture)
            if (
                url.scheme not in {"http", "https"}
                or not url.hostname
                or url.port == 0
                or url.username is not None
                or re.search(r"\s", picture)
            ):
                raise ValueError("picture: expected one HTTP(S) URL without credentials")
        return cls(
            sku=values["sku"],
            name=values["name"],
            description=values["description"],
            price=Decimal(price),
            stock=int(values["stock"]),
            currency=currency,
            id=values["id"],
            category_id=values["category_id"],
            category=values["category"],
            vendor=values["vendor"],
            picture=picture,
            prom_id=values["prom_id"],
            name_ua=values["name_ua"],
            description_ua=values["description_ua"],
        )


def validate(rows: Iterable[tuple[str, dict[str, str]]]) -> list[Product]:
    seen: dict[str, dict[str, str]] = {k: {} for k in ("sku", "id", "prom_id")}
    groups: dict[str, str] = {}
    products = []
    errors = []
    for location, row in rows:
        try:
            product = Product.parse(row)
            for field, values in seen.items():
                key = getattr(product, field)
                if key and key in values:
                    raise ValueError(f"duplicate {field} (first seen at {values[key]})")
            if groups.setdefault(product.category_id, product.category) != product.category:
                raise ValueError("category_id: conflicting group names")
            for field, values in seen.items():
                values[getattr(product, field)] = location
            products.append(product)
        except ValueError as exc:
            errors.append(f"{location}: {exc}")
    if errors:
        raise ValueError("\n".join(errors))
    if not products:
        raise ValueError("empty catalog")
    return products
