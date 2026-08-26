"""Run the reusable smart-fulfillment recommendation service."""

from __future__ import annotations

import argparse

from app.fulfillment import recommend_fulfillment


def main() -> None:
    parser = argparse.ArgumentParser(description="CrownHaul fulfillment recommendation demo")
    parser.add_argument("--product-id", type=int, default=114)
    parser.add_argument("--customer-location-id", type=int, default=1)
    parser.add_argument("--quantity", type=int, default=1)
    parser.add_argument(
        "--directed-routes",
        action="store_true",
        help="Use delivery_routes exactly as stored instead of the legacy bidirectional mode.",
    )
    args = parser.parse_args()

    recommendation = recommend_fulfillment(
        args.product_id,
        args.customer_location_id,
        args.quantity,
        bidirectional_routes=not args.directed_routes,
    )

    print("\n==============================================")
    print("       CROWNHAUL SMART FULFILLMENT")
    print("==============================================")
    print(f"Product         : {recommendation.product_name} (ID {recommendation.product_id})")
    print(f"Requested Qty   : {recommendation.quantity}")
    if not recommendation.options:
        print(recommendation.message or "No feasible fulfillment option.")
        return

    for item in recommendation.options:
        option = item.eligible_option
        print(f"\nVendor          : {option.vendor_name}")
        print(f"Warehouse       : {option.warehouse_name}")
        print(f"Price           : Rs.{option.price:,.2f}")
        print(f"Rating          : {option.rating}")
        print(f"Stock           : {option.stock}")
        print(f"Shipping Cost   : Rs.{item.shipping_cost:,.2f}")
        print("Route           :", " -> ".join(item.route.location_names))
        print(f"Price Score     : {item.score.price_score:.2f}")
        print(f"Rating Score    : {item.score.rating_score:.2f}")
        print(f"Stock Score     : {item.score.stock_score:.2f}")
        print(f"Shipping Score  : {item.score.shipping_score:.2f}")
        print(f"Final Score     : {item.score.final_score:.2f}")

    best = recommendation.recommended_option
    assert best is not None
    option = best.eligible_option
    print("\n==============================================")
    print("          RECOMMENDED OPTION")
    print("==============================================")
    print(f"Product         : {recommendation.product_name}")
    print(f"Requested Qty   : {recommendation.quantity}")
    print(f"Vendor          : {option.vendor_name}")
    print(f"Warehouse       : {option.warehouse_name}")
    print(f"Product Price   : Rs.{option.price:,.2f}")
    print(f"Vendor Rating   : {option.rating}")
    print(f"Available Stock : {option.stock}")
    print(f"Shipping Cost   : Rs.{best.shipping_cost:,.2f}")
    print(f"Price Score     : {best.score.price_score:.2f}")
    print(f"Rating Score    : {best.score.rating_score:.2f}")
    print(f"Stock Score     : {best.score.stock_score:.2f}")
    print(f"Shipping Score  : {best.score.shipping_score:.2f}")
    print(f"Final Score     : {best.score.final_score:.2f}")
    print("\nRoute:")
    for location_name in best.route.location_names:
        print("->", location_name)


if __name__ == "__main__":
    main()
