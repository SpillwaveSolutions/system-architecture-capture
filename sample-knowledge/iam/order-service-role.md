---
type: IamRole
title: order-service-role
description: IRSA/workload identity for order-service
tags:
  - sac
  - iam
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

# order-service-role

Permissions: read secrets for DB URL, write to Kafka, read cart Redis (limited).
