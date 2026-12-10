"""Request and response models for the CrownHaul API."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from app.matching import MAX_ORDER_LINES


class PaymentMethod(str, Enum):
    upi = "UPI"
    card = "CARD"
    net_banking = "NET_BANKING"
    cod = "COD"


class ProductResponse(BaseModel):
    product_id: int
    category_id: int
    category_name: str
    product_name: str
    brand: str | None = None
    description: str | None = None
    min_price: float | None = None
    seller_count: int = 0


class CustomerContextResponse(BaseModel):
    user_id: int
    name: str
    role: str


class DeliveryLocationResponse(BaseModel):
    location_id: int
    location_name: str
    city: str
    location_type: str
    latitude: float | None = None
    longitude: float | None = None


class CategoryResponse(BaseModel):
    category_id: int
    category_name: str
    product_count: int


class RouteEdgeResponse(BaseModel):
    route_id: int
    source_location_id: int
    destination_location_id: int
    distance_km: float
    travel_time_min: int
    shipping_cost: float


class NetworkResponse(BaseModel):
    locations: list[DeliveryLocationResponse]
    routes: list[RouteEdgeResponse]


class VendorListingResponse(BaseModel):
    vendor_id: int
    vendor_name: str
    warehouse_id: int
    warehouse_name: str
    warehouse_location_id: int
    price: float
    seller_rating: float | None = None
    available_stock: int
    return_days: int | None = None


class ProductPageResponse(BaseModel):
    items: list[ProductResponse]
    total: int
    page: int
    page_size: int


class ProductDetailResponse(BaseModel):
    product: ProductResponse
    vendor_listings: list[VendorListingResponse]


class VendorComparisonResponse(BaseModel):
    product: ProductResponse
    options: list[VendorListingResponse]


class FulfillmentRequest(BaseModel):
    product_id: int = Field(gt=0)
    customer_location_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class RouteResponse(BaseModel):
    location_ids: list[int]
    location_names: list[str]
    total_shipping_cost: float
    total_distance_km: float
    total_travel_time_min: int


class ScoreResponse(BaseModel):
    price_score: float
    rating_score: float
    stock_score: float
    shipping_score: float
    final_score: float


class FulfillmentOptionResponse(BaseModel):
    vendor_id: int
    vendor_name: str
    warehouse_id: int
    warehouse_name: str
    price: float
    rating: float
    stock: int
    shipping_cost: float
    route: RouteResponse
    scores: ScoreResponse


class FulfillmentResponse(BaseModel):
    product_id: int
    product_name: str | None
    customer_location_id: int
    quantity: int
    options: list[FulfillmentOptionResponse]
    recommended_option: FulfillmentOptionResponse | None


class MultiItemEntry(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class MultiItemRequest(BaseModel):
    items: list[MultiItemEntry] = Field(min_length=1, max_length=MAX_ORDER_LINES)
    customer_location_id: int = Field(gt=0)


class MatchingCandidateResponse(BaseModel):
    line_id: int
    product_id: int
    product_name: str
    vendor_id: int
    vendor_name: str
    warehouse_id: int
    warehouse_name: str
    available_stock: int
    unit_price: float
    product_cost: float
    shipping_cost: float
    route: RouteResponse
    scores: ScoreResponse


class MatchingAssignmentResponse(BaseModel):
    line_id: int
    product_id: int
    product_name: str | None
    allocated_quantity: int
    vendor_name: str
    warehouse_name: str
    product_cost: float
    shipping_cost: float
    selection_reason: str


class MultiItemResponse(BaseModel):
    customer_location_id: int
    candidates: list[MatchingCandidateResponse]
    assignments: list[MatchingAssignmentResponse]
    total_product_cost: float
    total_shipping_cost: float
    total_cost: float
    fulfillment_centers: list[list[int]]
    fragmentation_count: int
    split_count: int


class OrderRequest(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0)
    customer_location_id: int = Field(gt=0)
    payment_method: PaymentMethod
    selected_vendor_id: int | None = Field(default=None, gt=0)
    selected_warehouse_id: int | None = Field(default=None, gt=0)


class ShipmentResponse(BaseModel):
    shipment_id: int
    tracking_number: str
    status: str
    estimated_days: int


class OrderPlacementResponse(BaseModel):
    status: str
    message: str
    order_id: int | None = None
    product_name: str | None = None
    quantity: int | None = None
    vendor_name: str | None = None
    warehouse_name: str | None = None
    product_amount: float | None = None
    shipping_cost: float | None = None
    total_amount: float | None = None
    shipment: ShipmentResponse | None = None


class MultiItemOrderRequest(BaseModel):
    items: list[MultiItemEntry] = Field(min_length=1, max_length=MAX_ORDER_LINES)
    customer_location_id: int = Field(gt=0)
    payment_method: PaymentMethod


class PlacedLineResponse(BaseModel):
    order_item_id: int
    product_id: int
    product_name: str
    quantity: int
    unit_price: float
    subtotal: float
    vendor_name: str
    warehouse_id: int
    warehouse_name: str


class PlacedShipmentResponse(BaseModel):
    shipment_id: int
    warehouse_id: int
    warehouse_name: str
    shipping_cost: float
    estimated_days: int
    tracking_number: str
    status: str


class MultiItemOrderResponse(BaseModel):
    status: str
    message: str
    order_id: int
    lines: list[PlacedLineResponse]
    shipments: list[PlacedShipmentResponse]
    product_amount: float
    shipping_cost: float
    total_amount: float


class OrderDetailsResponse(BaseModel):
    order: dict[str, Any]
    items: list[dict[str, Any]]
    payment: dict[str, Any] | None
    fulfillment: list[dict[str, Any]]
    shipments: list[dict[str, Any]]


class OrderHistoryEntryResponse(BaseModel):
    order_id: int
    order_date: str
    product_name: str
    quantity: int
    total_amount: float
    status: str
    vendor_name: str | None = None
    warehouse_name: str | None = None
    shipment_status: str | None = None
    tracking_number: str | None = None


class OrderHistoryResponse(BaseModel):
    user_id: int
    orders: list[OrderHistoryEntryResponse]
