"""Source records for a fresh sandbox. Each source uses its own API vocabulary."""

DAY = "2025-03-12"


def at(time, day=DAY):
    return f"{day}T{time}:00Z"


def charge(order, payment, cents, time, state="succeeded"):
    return {
        "order_id": order, "payment_id": payment, "kind": "charge", "state": state,
        "payment_identity": f"ATTEMPT-{payment}", "obligation_id": f"CHECKOUT-{order}",
        "captured_at": at(time) if state == "succeeded" else None,
        "value_minor": cents, "currency_code": "usd", "updated_at": at(time),
    }


def reservation(order, record, sku, time="09:16", state="held"):
    return {
        "order_id": order, "reservation_id": record, "sku": sku, "units": 1,
        "allocation_state": state, "recorded_at": at(time),
    }


def shipment(order, tracking, state, time, day=DAY):
    return {
        "order_id": order, "tracking_code": tracking, "carrier": "Meridian Parcel",
        "scan_state": state, "scanned_at": at(time, day),
    }


RECORDS = {
    "orders": [
        {
            "order_id": "ORD-10482", "buyer": "Maya Chen", "item": "Studio Desk Lamp",
            "obligation_id": "CHECKOUT-ORD-10482",
            "total_cents": 12900, "currency": "USD", "placed_at": at("09:14"),
            "state": "in_fulfillment", "updated_at": at("09:18"),
        },
        {
            "order_id": "ORD-10483", "buyer": "Jordan Ellis", "item": "Transit Carryall",
            "obligation_id": "CHECKOUT-ORD-10483",
            "total_cents": 8450, "currency": "USD", "placed_at": at("10:02"),
            "state": "paid", "updated_at": at("10:03"),
        },
        {
            "order_id": "ORD-10484", "buyer": "Alex Morgan", "item": "Archive Shelf",
            "obligation_id": "CHECKOUT-ORD-10484",
            "total_cents": 21200, "currency": "USD", "placed_at": at("11:01"),
            "state": "shipped", "updated_at": at("11:20"), "tracking": "MDP-702184",
            "delivery_state": "exception", "delivery_updated_at": at("14:25", "2025-03-13"),
        },
        {
            "order_id": "ORD-10485", "buyer": "Sam Rivera", "item": "Weekender Kit",
            "obligation_id": "CHECKOUT-ORD-10485",
            "total_cents": 6600, "currency": "USD", "placed_at": at("12:00"),
            "state": "shipped", "updated_at": at("12:30"), "tracking": "MDP-702185",
            "delivery_state": "delivered", "delivery_updated_at": at("13:00", "2025-03-13"),
        },
        {
            "order_id": "ORD-10486", "buyer": "Riley Brooks", "item": "Field Notebook Set",
            "obligation_id": "CHECKOUT-ORD-10486",
            "total_cents": 3200, "currency": "USD", "placed_at": at("12:42"),
            "state": "in_fulfillment", "updated_at": at("12:50"),
        },
    ],
    "payments": [
        charge("ORD-10482", "PAY-89201", 12900, "09:15"),
        charge("ORD-10482", "PAY-89204", 12900, "09:22"),
        charge("ORD-10482", "PAY-89203", 12900, "09:21", "failed"),
        charge("ORD-10483", "PAY-89205", 8450, "10:03"),
        charge("ORD-10485", "PAY-89207", 6600, "12:01", "failed"),
        charge("ORD-10485", "PAY-89208", 6600, "12:02"),
        charge("ORD-10484", "PAY-89206", 21200, "11:02"),
        charge("ORD-10486", "PAY-89209", 3200, "12:43"),
        charge("ORD-10486", "PAY-89210", 3200, "12:44"),
        {
            "order_id": "ORD-10486", "payment_id": "REF-491", "kind": "refund",
            "charge_id": "PAY-89210", "state": "succeeded", "value_minor": 3200,
            "currency_code": "usd", "updated_at": at("12:47"),
        },
    ],
    "inventory": [
        reservation("ORD-10482", "INV-62018", "LAMP-STUDIO", state="picked"),
        reservation("ORD-10483", "INV-62019", "BAG-TRANSIT", "10:05"),
        reservation("ORD-10484", "INV-62020", "SHELF-ARCHIVE", "11:11", "picked"),
        reservation("ORD-10485", "INV-62021", "KIT-WEEKENDER", "12:15", "picked"),
        reservation("ORD-10486", "INV-62022", "NOTES-FIELD", "12:48", "picked"),
    ],
    "shipping": [
        shipment("ORD-10484", "MDP-702184", "accepted", "11:20"),
        shipment("ORD-10484", "MDP-702184", "delivered", "14:12", "2025-03-13"),
        shipment("ORD-10485", "MDP-702185", "accepted", "12:30"),
        shipment("ORD-10485", "MDP-702185", "delivered", "12:55", "2025-03-13"),
    ],
}
