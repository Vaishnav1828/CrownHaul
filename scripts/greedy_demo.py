"""Run the original price/rating/stock-only ranking as a reusable demo."""

from __future__ import annotations

import argparse

from app.db import oracle_connection
from app.fulfillment import find_eligible_vendor_warehouse_options
from app.scoring import ScoringWeights, score_fulfillment_options


def main() -> None:
    parser = argparse.ArgumentParser(description="CrownHaul greedy ranking demo")
    parser.add_argument("--product-id", type=int, default=114)
    parser.add_argument("--quantity", type=int, default=1)
    args = parser.parse_args()

    with oracle_connection() as connection:
        options = find_eligible_vendor_warehouse_options(
            connection, args.product_id, args.quantity
        )

    scores = score_fulfillment_options(
        [
            {
                "price": option.price,
                "rating": option.rating,
                "stock": float(option.stock),
                "shipping_cost": 0.0,
            }
            for option in options
        ],
        weights=ScoringWeights(price=0.60, rating=0.25, stock=0.15, shipping=0.0),
    )
    ranked = sorted(
        zip(options, scores, strict=True),
        key=lambda item: item[1].final_score,
        reverse=True,
    )

    print("\n======================================")
    print("CROWNHAUL GREEDY FULFILLMENT OPTIMIZER")
    print("======================================")
    if not ranked:
        print("No available fulfillment option found.")
        return

    for option, score in ranked:
        print(f"\nVendor      : {option.vendor_name}")
        print(f"Warehouse   : {option.warehouse_name}")
        print(f"Price       : Rs.{option.price:,.2f}")
        print(f"Rating      : {option.rating}")
        print(f"Stock       : {option.stock}")
        print(f"Score       : {score.final_score:.2f}")

    option, score = ranked[0]
    print("\n======================================")
    print("RECOMMENDED FULFILLMENT OPTION")
    print("======================================")
    print("Vendor     :", option.vendor_name)
    print("Warehouse  :", option.warehouse_name)
    print(f"Price      : Rs.{option.price:,.2f}")
    print("Rating     :", option.rating)
    print("Stock      :", option.stock)
    print(f"Score      : {score.final_score:.2f}")


if __name__ == "__main__":
    main()
