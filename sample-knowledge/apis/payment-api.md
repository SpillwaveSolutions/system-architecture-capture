---
type: ApiContract
title: Payment Service API
description: Internal payment intents API
tags:
  - sac
  - api
  - internal
  - pci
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

# Payment Service API

- `POST /intents` — create payment intent
- `POST /intents/{id}/capture` — capture
