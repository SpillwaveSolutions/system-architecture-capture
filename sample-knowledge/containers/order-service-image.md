---
type: ContainerImage
title: order-service image
description: Multi-stage Dockerfile for order-service
tags:
  - sac
  - container
base_image: "eclipse-temurin:21-jre"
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

# order-service image

Multi-stage: maven build → distroless/jre runtime. Exposes 8080.
