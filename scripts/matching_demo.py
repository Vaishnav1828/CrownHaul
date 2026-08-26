"""Plan a multi-item fulfillment assignment without creating an order."""

from __future__ import annotations

import argparse

from app.matching import recommend_multi_item_fulfillment


def parse_items(values: list[str]) -> list[dict[str, int]]:
    items: list[dict[str, int]] = []
    for value in values:
        try:
            product_id, quantity = value.split(":", maxsplit=1)
            items.append({"product_id": int(product_id), "quantity": int(quantity)})
        except ValueError as error:
            raise argparse.ArgumentTypeError(
                f"Invalid item '{value}'. Use PRODUCT_ID:QUANTITY, for example 114:1."
            ) from error
    return items


def main() -> None:
    parser = argparse.ArgumentParser(description="CrownHaul multi-item matching demo")
    parser.add_argument("--items", nargs="+", required=True, help="PRODUCT_ID:QUANTITY pairs")
    parser.add_argument("--customer-location-id", type=int, required=True)
    parser.add_argument("--directed-routes", action="store_true")
    args = parser.parse_args()

    result = recommend_multi_item_fulfillment(
        parse_items(args.items),
        args.customer_location_id,
        bidirectional_routes=not args.directed_routes,
    )

    print("\n====================================================")
    print(" CROWNHAUL CAPACITY-AWARE MULTI-ITEM FULFILLMENT")
    print("====================================================")
    print("Planning only: no order, payment, or inventory update is created.")
    print("\nOrder items:")
    for line in result.order_items:
        print(f"- {line.product_name} (ID {line.product_id}) x {line.quantity}")
    print(f"\nCandidate edges: {len(result.candidates)}")
    for candidate in result.candidates:
        print(
            f"- Line {candidate.line_id}: {candidate.vendor_name} / "
            f"{candidate.warehouse_name}; product Rs.{candidate.product_cost:,.2f}; "
            f"route Rs.{candidate.shipping_cost:,.2f}; score {candidate.score.final_score:.2f}"
        )
    if not result.is_feasible:
        print(result.message or "No feasible assignment.")
        return

    print("\nSelected assignments:")
    for assignment in result.assignments:
        candidate = assignment.candidate
        print(f"\nProduct          : {assignment.line.product_name} x {assignment.allocated_quantity}")
        print(f"Vendor/Warehouse : {candidate.vendor_name} / {candidate.warehouse_name}")
        print(f"Available stock  : {candidate.available_stock}")
        print(f"Product cost     : Rs.{assignment.product_cost:,.2f}")
        print(f"Route cost       : Rs.{candidate.shipping_cost:,.2f}")
        print("Route            :", " -> ".join(candidate.route.location_names))
        print("Why selected     :", assignment.selection_reason)

    print("\nSummary:")
    print(f"Product cost total : Rs.{result.total_product_cost:,.2f}")
    print(f"Shipping total     : Rs.{result.total_shipping_cost:,.2f}")
    print(f"Total cost        : Rs.{result.total_cost:,.2f}")
    print(f"Fulfillment centers: {len(result.fulfillment_centers)}")
    print(f"Fragmentation     : {result.fragmentation_count}")
    print(f"Split count       : {result.split_count}")


if __name__ == "__main__":
    main()
