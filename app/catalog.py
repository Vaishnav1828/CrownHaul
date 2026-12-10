"""Read-only catalog queries used by the API and future UI."""

from __future__ import annotations

from dataclasses import dataclass

import oracledb

from .db import get_connection


class CatalogProductNotFoundError(ValueError):
    """Raised when a requested catalog product does not exist."""


@dataclass(frozen=True)
class CatalogProduct:
    product_id: int
    category_id: int
    category_name: str
    product_name: str
    brand: str | None
    description: str | None
    min_price: float | None = None
    seller_count: int = 0


@dataclass(frozen=True)
class CatalogVendorListing:
    vendor_id: int
    vendor_name: str
    warehouse_id: int
    warehouse_name: str
    warehouse_location_id: int
    price: float
    seller_rating: float | None
    available_stock: int
    return_days: int | None


@dataclass(frozen=True)
class ProductPage:
    items: tuple[CatalogProduct, ...]
    total: int
    page: int
    page_size: int


def _product_from_row(row: tuple[object, ...]) -> CatalogProduct:
    return CatalogProduct(
        product_id=int(row[0]),
        category_id=int(row[1]),
        category_name=str(row[2]),
        product_name=str(row[3]),
        brand=row[4],
        description=row[5],
        min_price=float(row[6]) if len(row) > 6 and row[6] is not None else None,
        seller_count=int(row[7]) if len(row) > 7 and row[7] is not None else 0,
    )


def list_products(
    *, search: str | None = None, category: int | None = None, page: int = 1, page_size: int = 20,
    connection: oracledb.Connection | None = None,
) -> ProductPage:
    """Return a paginated product catalog using optional name/brand search."""

    if page <= 0 or page_size <= 0:
        raise ValueError("page and page_size must be greater than zero.")
    if category is not None and category <= 0:
        raise ValueError("category must be greater than zero.")
    search_pattern = f"%{search.strip().lower()}%" if search and search.strip() else None
    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        binds = {"search": search_pattern, "category": category}
        where = """
            WHERE (:search IS NULL OR LOWER(p.product_name) LIKE :search OR LOWER(NVL(p.brand, '')) LIKE :search)
              AND (:category IS NULL OR p.category_id = :category)
        """
        with active_connection.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) FROM products p {where}", binds)
            total = int(cursor.fetchone()[0])
            cursor.execute(
                f"""
                SELECT product_id, category_id, category_name, product_name, brand, description,
                       min_price, seller_count
                FROM (
                    SELECT p.product_id, p.category_id, c.category_name, p.product_name,
                           p.brand, p.description, offers.min_price, NVL(offers.seller_count, 0) AS seller_count,
                           ROW_NUMBER() OVER (ORDER BY p.product_id) AS row_number
                    FROM products p
                    JOIN categories c ON c.category_id = p.category_id
                    LEFT JOIN (
                        -- live offers: active listings with stock in the vendor's own warehouse
                        SELECT vp.product_id, MIN(vp.price) AS min_price,
                               COUNT(DISTINCT vp.vendor_id) AS seller_count
                          FROM vendor_products vp
                          JOIN vendors v ON v.vendor_id = vp.vendor_id AND v.status = 'ACTIVE'
                          JOIN warehouses w ON w.vendor_id = vp.vendor_id
                          JOIN inventory i ON i.warehouse_id = w.warehouse_id
                                          AND i.product_id = vp.product_id AND i.quantity > 0
                         WHERE vp.status = 'ACTIVE'
                         GROUP BY vp.product_id
                    ) offers ON offers.product_id = p.product_id
                    {where}
                )
                WHERE row_number BETWEEN :first_row AND :last_row
                ORDER BY product_id
                """,
                {**binds, "first_row": (page - 1) * page_size + 1, "last_row": page * page_size},
            )
            products = tuple(_product_from_row(row) for row in cursor)
        return ProductPage(products, total, page, page_size)
    finally:
        if owns_connection:
            active_connection.close()


def get_product(
    product_id: int, *, connection: oracledb.Connection | None = None
) -> CatalogProduct:
    """Fetch a product and category, raising a clear not-found error."""

    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        with active_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT p.product_id, p.category_id, c.category_name, p.product_name,
                       p.brand, p.description
                FROM products p
                JOIN categories c ON c.category_id = p.category_id
                WHERE p.product_id = :product_id
                """,
                product_id=product_id,
            )
            row = cursor.fetchone()
        if row is None:
            raise CatalogProductNotFoundError(f"Product ID {product_id} does not exist.")
        return _product_from_row(row)
    finally:
        if owns_connection:
            active_connection.close()


def get_product_vendor_listings(
    product_id: int, *, connection: oracledb.Connection | None = None
) -> tuple[CatalogVendorListing, ...]:
    """Return currently active, in-stock vendor warehouse listings for a product."""

    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        get_product(product_id, connection=active_connection)
        with active_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT v.vendor_id, v.vendor_name, w.warehouse_id, w.warehouse_name,
                       w.location_id, vp.price, vp.seller_rating, i.quantity, vp.return_days
                FROM vendor_products vp
                JOIN vendors v ON v.vendor_id = vp.vendor_id
                JOIN warehouses w ON w.vendor_id = v.vendor_id
                JOIN inventory i ON i.warehouse_id = w.warehouse_id
                                AND i.product_id = vp.product_id
                WHERE vp.product_id = :product_id
                  AND v.status = 'ACTIVE'
                  AND vp.status = 'ACTIVE'
                  AND i.quantity > 0
                ORDER BY vp.price, v.vendor_id, w.warehouse_id
                """,
                product_id=product_id,
            )
            return tuple(
                CatalogVendorListing(
                    vendor_id=int(row[0]), vendor_name=str(row[1]), warehouse_id=int(row[2]),
                    warehouse_name=str(row[3]), warehouse_location_id=int(row[4]),
                    price=float(row[5]), seller_rating=float(row[6]) if row[6] is not None else None,
                    available_stock=int(row[7]), return_days=int(row[8]) if row[8] is not None else None,
                )
                for row in cursor
            )
    finally:
        if owns_connection:
            active_connection.close()


def list_categories(*, connection: oracledb.Connection | None = None) -> list[dict[str, object]]:
    """Every category with how many products it holds, for the category strip."""

    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        with active_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT c.category_id, c.category_name, COUNT(p.product_id)
                FROM categories c LEFT JOIN products p ON p.category_id = c.category_id
                GROUP BY c.category_id, c.category_name
                ORDER BY c.category_id
                """
            )
            return [{"category_id": int(r[0]), "category_name": str(r[1]), "product_count": int(r[2])} for r in cursor]
    finally:
        if owns_connection:
            active_connection.close()
