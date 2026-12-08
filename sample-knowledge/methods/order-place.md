---
type: Method
title: Order.place
description: Places the order and emits OrderPlaced
tags:
  - method
language: java
status: active
truth_state: current
links:
  - target: /classes/order.md
    rel: has_method
  - target: /events/order-placed.md
    rel: emits
timestamp: "2026-08-09T12:20:27Z"
verified:
  - by: okf-migrate/0.3
    at: "2026-08-09T12:20:27Z"
x-sbc-legacy:
  verified: true
---

# Order.place

**Method** that transitions Draft → Placed and emits OrderPlaced.
