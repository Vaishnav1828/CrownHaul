"""Catalog and vendor-comparison endpoints."""

from fastapi import APIRouter, Query

from app.catalog import get_product, get_product_vendor_listings, list_categories, list_products
from app.api.schemas import (
    CategoryResponse,
    ProductDetailResponse, ProductPageResponse, ProductResponse,
    VendorComparisonResponse, VendorListingResponse,
)


router = APIRouter(prefix="/api/products", tags=["products"])
categories_router = APIRouter(prefix="/api/categories", tags=["products"])


@categories_router.get("", response_model=list[CategoryResponse])
def categories() -> list[CategoryResponse]:
    return [CategoryResponse(**row) for row in list_categories()]


def _product_response(product: object) -> ProductResponse:
    return ProductResponse(**product.__dict__)


def _listing_response(listing: object) -> VendorListingResponse:
    return VendorListingResponse(**listing.__dict__)


@router.get("", response_model=ProductPageResponse)
def products(
    search: str | None = None,
    category: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, gt=0),
    page_size: int = Query(default=20, gt=0, le=100),
) -> ProductPageResponse:
    result = list_products(search=search, category=category, page=page, page_size=page_size)
    return ProductPageResponse(
        items=[_product_response(product) for product in result.items],
        total=result.total, page=result.page, page_size=result.page_size,
    )


@router.get("/{product_id}", response_model=ProductDetailResponse)
def product_details(product_id: int) -> ProductDetailResponse:
    product = get_product(product_id)
    listings = get_product_vendor_listings(product_id)
    return ProductDetailResponse(
        product=_product_response(product),
        vendor_listings=[_listing_response(listing) for listing in listings],
    )


@router.get("/{product_id}/vendors", response_model=VendorComparisonResponse)
def vendor_comparison(product_id: int) -> VendorComparisonResponse:
    product = get_product(product_id)
    listings = get_product_vendor_listings(product_id)
    return VendorComparisonResponse(
        product=_product_response(product),
        options=[_listing_response(listing) for listing in listings],
    )
