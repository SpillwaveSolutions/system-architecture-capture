---
type: Deployment
title: order-service prod deploy
description: Helm release order-service in prod
tags:
  - sac
  - deployment
strategy: rolling
replicas: 6
status: active
truth_state: current
timestamp: "2026-08-09T00:00:00Z"
links:
  - target: /environments/prod.md
    rel: deploys_to
verified:
  - by: okf-migrate/0.3
    at: "2026-08-09T00:00:00Z"
x-sbc-legacy:
  verified: true
---

# order-service prod deploy

Rolling update, maxUnavailable=1. HPA 6–20 on CPU 60%.

## Related

- [Prod](/environments/prod.md) (`deploys_to`)
