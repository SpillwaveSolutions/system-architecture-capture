---
type: MessageQueue
title: orders-bus
description: Kafka topic family for order domain events
tags:
  - sac
  - messaging
  - kafka
engine: kafka
status: active
truth_state: current
timestamp: "2026-08-09T00:00:00Z"
links: []
verified:
  - by: okf-migrate/0.3
    at: "2026-08-09T00:00:00Z"
x-sbc-legacy:
  verified: true
---

# orders-bus

Topics: `order.placed`, `order.cancelled`, `payment.captured`.
