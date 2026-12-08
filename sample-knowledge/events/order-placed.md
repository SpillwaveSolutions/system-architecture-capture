---
title: OrderPlaced
description: Domain event emitted when an order is confirmed.
tags:
  - event
  - orders
  - kafka
status: active
truth_state: current
links:
  - target: /services/order-service.md
    rel: emits
  - target: /messaging/orders-topic.md
    rel: streams_to
type: Event
timestamp: "2026-08-09T11:07:21Z"
verified:
  - by: okf-migrate/0.3
    at: "2026-08-09T11:07:21Z"
x-sbc-legacy:
  verified: true
---

# OrderPlaced

Domain **Event** for confirmed orders.

## Related

- [Order Service](/services/order-service.md)
