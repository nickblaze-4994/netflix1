# Executive Summary — Tier-0 Commerce Resilience Program

**To:** VP, Growth Commerce Platform
**From:** TPM, Commerce Resilience
**Date:** 2026-05-08
**Status:** Recommendation, awaiting approval

---

### Problem

Over the last 90 days, five Tier-0 incidents on our subscription commerce platform produced **$668k in revenue impact** (~$2.7M annualized) and one customer-trust event (1,240 duplicate charges in April). The two SEV1s share a root cause: **single points of failure in payment orchestration that we know about but have not invested to harden** — narrow BIN failover routing during the Stripe outage, and a missing idempotency guarantee on the retry worker that survived a config push.

A third risk — partner billing reconciliation — is structurally exposed: $148k sat undisputed for a week during the T-Mobile file delay because we have no daily dollar-exposure threshold tied to a paging policy.

### Why now

Three drivers compound the next 6 months: the ads-supported tier doubles partner-billing volume (more files, more reconciliation surface), Q3 international expansion adds two new providers in LATAM, and the holiday traffic shape begins in Q4. **Each of these widens blast radius on the same systems that just produced our SEV1s.** Doing nothing means the next outage is more expensive than the last.

### Recommendation

Run an **8-week Tier-0 Commerce Resilience program** scoped to three workstreams. Total ask: 4 engineers (Payments, Partner Billing, Commerce SRE) at 60% allocation, plus this TPM full-time. Outcomes are measurable on the existing dashboard:

1. **Eliminate idempotency gaps end-to-end** — defense-in-depth at orchestrator + provider, plus a synthetic dup-charge test that gates every retry-worker deploy.
2. **Expand provider failover coverage** — broaden BIN routing rules with a pre-approved playbook so on-call can act without inventing routing in-incident; quarterly GameDay to validate.
3. **Productionize partner reconciliation alerting** — dollar-exposure SLO with paging policy; second-source via real-time API for top-3 partners by volume.

### Tradeoffs

| Option | Pros | Cons | Recommendation |
|---|---|---|---|
| Do nothing, react to the next incident | Zero engineering ask now | Next SEV1 likely costs > $500k; trust hit compounds | Reject |
| Full re-platform of payment orchestration | Solves long-term | 9-12 months; team can't deliver ads-tier work in parallel | Defer to FY27 planning |
| **Targeted 8-week program (this proposal)** | Closes known SEV1 root causes; aligns with ads-tier readiness | Requires partial allocation from 3 teams | **Recommend** |

### Top risks to the program itself

| Risk | Mitigation |
|---|---|
| Engineering capacity contention with ads-tier launch | TPM-led capacity review weekly; named backups on each workstream |
| Partner-side dependency for second-source API | Start partner conversations week 1; not all partners required for v1 milestone |
| Scope creep into broader resilience work | Explicit non-goals documented; scope-change goes through this TPM |

### Next steps

- **Week of 2026-05-12** — Confirm engineering allocations with directors; lock kickoff date.
- **2026-05-19** — Program kickoff, first Tier-0 GameDay scheduled for week 4.
- **2026-07-07** — Program close; readout to this group on SLO movement and ads-tier readiness.

The full program plan, risk register, and operational dashboard are in this repo. The dashboard's executive view is the metric set we'll review weekly during the program.
