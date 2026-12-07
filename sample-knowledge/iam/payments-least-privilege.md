---
type: IamPolicy
title: payments-least-privilege
description: Payment service IAM policy
tags:
  - sac
  - iam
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

# payments-least-privilege

Deny: raw secret list. Allow: specific Stripe secret ARN, KMS decrypt for that secret only.
