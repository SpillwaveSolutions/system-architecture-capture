---
type: TraceSource
title: Jaeger
description: Distributed traces via OTel
tags:
  - sac
  - observability
  - traces
status: active
truth_state: current
timestamp: "2026-08-09T00:00:00Z"
links:
  - target: /services/order-service.md
    rel: observed_by
verified:
  - by: okf-migrate/0.3
    at: "2026-08-09T00:00:00Z"
x-sbc-legacy:
  verified: true
---

# Jaeger

OTel collectors in mesh. Sampling 10% prod, 100% errors.

## Related

- [Order Service](/services/order-service.md) (`observed_by`)
