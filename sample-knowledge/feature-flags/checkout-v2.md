---
type: FeatureFlag
title: checkout-v2
description: Gradual rollout of checkout redesign
tags:
  - sac
  - feature-flag
provider: launchdarkly
status: active
truth_state: current
timestamp: "2026-08-09T00:00:00Z"
links:
  - target: /services/order-service.md
    rel: flagged_by
verified:
  - by: okf-migrate/0.3
    at: "2026-08-09T00:00:00Z"
x-sbc-legacy:
  verified: true
---

# checkout-v2

25% prod traffic. Targets order-service + cart-service.

## Related

- [Order Service](/services/order-service.md) (`flagged_by`)
