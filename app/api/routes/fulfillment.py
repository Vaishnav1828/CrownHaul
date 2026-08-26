"""Single-item and multi-item fulfillment planning endpoints."""

from fastapi import APIRouter, HTTPException

from app.api.schemas import (
    FulfillmentOptionResponse, FulfillmentRequest, FulfillmentResponse,
    MatchingAssignmentResponse, MatchingCandidateResponse, MultiItemRequest,
    MultiItemResponse, RouteResponse, ScoreResponse,
)
from app.fulfillment import recommend_fulfillment
from app.matching import recommend_multi_item_fulfillment


router = APIRouter(prefix="/api/fulfillment", tags=["fulfillment"])


def _route_response(route: object) -> RouteResponse:
    return RouteResponse(
        location_ids=list(route.location_ids), location_names=list(route.location_names),
        total_shipping_cost=route.total_shipping_cost, total_distance_km=route.total_distance_km,
        total_travel_time_min=route.total_travel_time_min,
    )


def _score_response(score: object) -> ScoreResponse:
    return ScoreResponse(**score.as_dict())


def _option_response(item: object) -> FulfillmentOptionResponse:
    option = item.eligible_option
    return FulfillmentOptionResponse(
        vendor_id=option.vendor_id, vendor_name=option.vendor_name,
        warehouse_id=option.warehouse_id, warehouse_name=option.warehouse_name,
        price=option.price, rating=option.rating, stock=option.stock,
        shipping_cost=item.shipping_cost, route=_route_response(item.route),
        scores=_score_response(item.score),
    )


@router.post("/recommend", response_model=FulfillmentResponse)
def recommend(request: FulfillmentRequest) -> FulfillmentResponse:
    result = recommend_fulfillment(
        request.product_id, request.customer_location_id, request.quantity
    )
    if not result.is_feasible:
        raise HTTPException(status_code=409, detail=result.message or "No feasible fulfillment option.")
    options = [_option_response(option) for option in result.options]
    return FulfillmentResponse(
        product_id=result.product_id, product_name=result.product_name,
        customer_location_id=result.customer_location_id, quantity=result.quantity,
        options=options, recommended_option=options[0],
    )


@router.post("/multi-item", response_model=MultiItemResponse)
def multi_item(request: MultiItemRequest) -> MultiItemResponse:
    result = recommend_multi_item_fulfillment(
        [item.model_dump() if hasattr(item, "model_dump") else item.dict() for item in request.items],
        request.customer_location_id,
    )
    if not result.is_feasible:
        raise HTTPException(status_code=409, detail=result.message or "No feasible multi-item assignment.")
    candidates = [
        MatchingCandidateResponse(
            line_id=item.line_id, product_id=item.product_id, product_name=item.product_name,
            vendor_id=item.vendor_id, vendor_name=item.vendor_name, warehouse_id=item.warehouse_id,
            warehouse_name=item.warehouse_name, available_stock=item.available_stock,
            unit_price=item.unit_price, product_cost=item.product_cost, shipping_cost=item.shipping_cost,
            route=_route_response(item.route), scores=_score_response(item.score),
        )
        for item in result.candidates
    ]
    assignments = [
        MatchingAssignmentResponse(
            line_id=item.line.line_id, product_id=item.line.product_id,
            product_name=item.line.product_name, allocated_quantity=item.allocated_quantity,
            vendor_name=item.candidate.vendor_name, warehouse_name=item.candidate.warehouse_name,
            product_cost=item.product_cost, shipping_cost=item.candidate.shipping_cost,
            selection_reason=item.selection_reason,
        )
        for item in result.assignments
    ]
    return MultiItemResponse(
        customer_location_id=request.customer_location_id, candidates=candidates, assignments=assignments,
        total_product_cost=result.total_product_cost, total_shipping_cost=result.total_shipping_cost,
        total_cost=result.total_cost, fulfillment_centers=[list(center) for center in result.fulfillment_centers],
        fragmentation_count=result.fragmentation_count, split_count=result.split_count,
    )
