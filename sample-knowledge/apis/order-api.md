---
type: ApiContract
title: Order Service API
description: Internal gRPC/REST order API
tags:
  - sac
  - api
  - internal
status: active
truth_state: current
protocol: grpc+rest
timestamp: "2026-08-09T00:00:00Z"
links: []
verified:
  - by: okf-migrate/0.3
    at: "2026-08-09T00:00:00Z"
x-sbc-legacy:
  verified: true
---

# Order Service API

- `POST /orders` — place order
- `GET /orders/{id}` — fetch
- `POST /orders/{id}/cancel` — cancel
