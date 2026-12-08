---
type: ActivityDiagram
title: Checkout activity
description: ActivityDiagram for Northstar demo (mermaid)
tags:
  - diagram
  - mermaid
  - northstar
diagram_format: mermaid
diagram_kind: ActivityDiagram
status: active
truth_state: current
links:
  - target: /systems/northstar-commerce.md
    rel: visualizes
  - target: /clients/storefront-web.md
    rel: related_to
timestamp: "2026-08-09T12:20:27Z"
verified:
  - by: okf-migrate/0.3
    at: "2026-08-09T12:20:27Z"
x-sbc-legacy:
  verified: true
---

# Checkout activity

**Kind:** ActivityDiagram  
**Format:** mermaid

## Diagram

```mermaid
flowchart TD
  A[Browse catalog] --> B[Add to cart]
  B --> C[Start checkout]
  C --> D{Payment ok?}
  D -->|yes| E[Place order]
  D -->|no| F[Show error]
  E --> G[Emit OrderPlaced]
```

## Related

- [System](/systems/northstar-commerce.md)
