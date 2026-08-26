"""Run the transactional CrownHaul single-item order placement demo."""

from __future__ import annotations

import argparse

from app.orders import place_order


def main() -> None:
    parser = argparse.ArgumentParser(description="CrownHaul transactional order demo")
    parser.add_argument("--user-id", type=int, required=True)
    parser.add_argument("--product-id", type=int, required=True)
    parser.add_argument("--quantity", type=int, required=True)
    parser.add_argument("--customer-location-id", type=int, required=True)
    parser.add_argument("--payment-method", required=True, choices=["UPI", "CARD", "NET_BANKING", "COD"])
    args = parser.parse_args()

    result = place_order(
        user_id=args.user_id,
        product_id=args.product_id,
        quantity=args.quantity,
        customer_location_id=args.customer_location_id,
        payment_method=args.payment_method,
    )

    print("\n==============================================")
    print("       CROWNHAUL TRANSACTIONAL ORDER")
    print("==============================================")
    print("Transaction Status :", result.status)
    print("Message            :", result.message)
    if not result.is_successful:
        return

    assert result.shipment is not None
    print("Product            :", result.product_name)
    print("Quantity           :", result.quantity)
    print("Selected Vendor    :", result.vendor_name)
    print("Selected Warehouse :", result.warehouse_name)
    print(f"Product Amount     : Rs.{result.product_amount:,.2f}")
    print(f"Shipping Cost      : Rs.{result.shipping_cost:,.2f}")
    print(f"Total Amount       : Rs.{result.total_amount:,.2f}")
    print("Order ID           :", result.order_id)
    print("Shipment ID        :", result.shipment.shipment_id)
    print("Tracking Number    :", result.shipment.tracking_number)
    print("Shipment Status    :", result.shipment.status)


if __name__ == "__main__":
    main()
