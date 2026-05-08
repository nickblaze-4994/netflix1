# Risk Register & Failure Runbooks

A live document a Tier-0 commerce TPM would maintain. The top section is the **risk register** — the rolling list reviewed in weekly ops meetings. The lower section is **detailed runbooks** for the three failure modes most likely to bite a Netflix-scale subscription business: an external dependency outage, an internal logic bug, and a B2B reconciliation failure.

The runbooks are written in the form a real on-call would read at 2am. Each names the dashboard panels (in [`dashboard/app.py`](../dashboard/app.py)) that detect it.

---

## Risk register — top 10

Ratings: **L** = likelihood (1–5), **I** = impact (1–5). Owner is the accountable team / TPM.

| # | Risk | L | I | Owner | Primary mitigation | Status |
|---|---|---|---|---|---|---|
| R1 | Single payment provider outage cascades to revenue capture | 4 | 5 | Payments | Multi-provider routing, circuit breakers, BIN-aware failover; tested quarterly via GameDay | Mitigated, monitored |
| R2 | Retry / dunning bug causes duplicate charges | 2 | 5 | Payments + Finance | Idempotency keys on `(subscription_id, billing_period)`; dup-charge alarm; kill-switch on retry worker | Mitigated, post-INC-2026-0402 hardening |
| R3 | Bad pricing config push (wrong price for a region/cohort) | 3 | 5 | Plans & Pricing | Two-person review on pricing PRs, dry-run validator, staged rollout 1% → 10% → 100% | Open — staged rollout not yet enforced for promo pricing |
| R4 | Partner billing file delay / schema mismatch | 4 | 3 | Partner Billing | Two-way recon engine, partner SLA contracts, on-call rotation | Mitigated |
| R5 | Ledger drift between commerce events and finance ETL | 2 | 5 | Commerce SRE + Finance | Daily reconciliation job, alarm on drift > $5k/day, append-only ledger semantics | Open — drift alarm threshold tuned too loose |
| R6 | Entitlement service lag (paid customer sees "subscribe" prompt) | 3 | 4 | Entitlement | Event-driven activation < 5s p95; fallback synchronous read after payment | Mitigated |
| R7 | Invoice service GC / dependency upgrade regresses p95 latency | 3 | 2 | Invoicing | Canary deploy with synthetic invoice gen; SLO burn-rate alert | Mitigated, see INC-2026-0228 |
| R8 | 3DS / SCA rule changes by regulator or provider | 3 | 3 | Risk + Payments | Stay in adapter, simulate quarterly, regional A/B before global rollout | Open — Adyen 3DS push caused INC-2026-0510 |
| R9 | On-call gap during regional holidays | 2 | 3 | Commerce SRE | Follow-the-sun rotation, named backup for every primary | Mitigated |
| R10 | Observability blind spot — partner reconciliation dollar exposure | 2 | 4 | Partner Billing TPM | Dollar-exposure metric added to Tier-0 dashboard (this portfolio's `partner_reconciliation` page) | Open — alarm thresholds in review |

The dashboard's **Executive view** renders the live signal for R1, R2, R4, R6, and R10. Risks with no live SLO are flagged here so they don't disappear from program awareness.

---

## Runbook 1 — Payment provider outage

**Last invoked:** [INC-2026-0315-01](../dashboard/data/incidents.csv) — Stripe US-East regional outage, 3h27m, $412k revenue impact.

### Trigger
- Payment success rate < 95% for 5 minutes for any single provider, OR
- Provider adapter circuit breaker open for > 2 minutes, OR
- Provider status page declares incident affecting card auth or capture.

### Blast radius
- 100% of new signups using the affected provider's region.
- Recurring renewals queued during the window land in retry queue → multiplies retry pressure for the next 7 days.
- Customer-facing checkout failures → conversion funnel drop visible in growth dashboards.

### Detection
- **Primary:** Tier-0 dashboard → Payments deep-dive → "Success rate by provider." Drop below the dashed 99% SLO line is the signal.
- **Secondary:** Provider 5xx rate alarm; circuit-breaker state metric; sudden retry queue depth growth.

### Owners
- **Primary:** Payments oncall.
- **Secondary:** Commerce SRE.
- **Comms:** Customer Comms TPM (CX-facing message), Finance Recon (revenue impact estimate within 4 hours).

### Failure / recovery sequence

```mermaid
sequenceDiagram
    participant Mon as Monitoring
    participant PO as Payment Orch
    participant S as Stripe Adapter
    participant A as Adyen Adapter
    participant R as Retry Queue
    participant OC as Oncall

    Mon->>OC: Page — Stripe success < 90%
    PO->>S: capture
    S--xPO: 503
    PO->>PO: Open circuit breaker on Stripe
    PO->>A: capture (failover)
    alt BIN routable to Adyen
        A-->>PO: success
    else BIN excluded from Adyen routing
        PO->>R: enqueue retry
    end
    OC->>PO: Verify failover %, expand BIN routing if safe
    Note over Mon,OC: When Stripe success > 99% for 15min,<br/>oncall closes circuit breaker
    Mon->>OC: All clear; replay queued retries
    R->>PO: replay (idempotency-protected)
```

### Mitigation steps (in order)
1. **Confirm** — check provider status page; verify metrics are not a monitoring artifact.
2. **Contain** — verify circuit breaker is open. If not, force-open via runbook command.
3. **Failover** — confirm secondary provider routing % is climbing. If BIN-routing rules are too narrow, expand rules per pre-approved list (do **not** invent new routing in-incident).
4. **Throttle retries** — preempt retry storm by lowering retry-worker concurrency until primary recovers.
5. **Comms** — post in #commerce-incidents and notify CX. Surface revenue impact estimate at 30, 60, 120 min marks.

### Recovery
- Wait for primary provider success rate ≥ 99% sustained for 15 min before closing breaker.
- Replay queued payments through retry worker (idempotency-protected; no dup charges).
- Confirm ledger reconciles within 24h.

### Post-incident
- 5-day deadline for blameless post-mortem.
- Permanent action: review BIN routing exclusions; if exclusions caused customer-facing failure, justify or remove.
- Update GameDay scenario library.

---

## Runbook 2 — Duplicate charge from retry storm

**Last invoked:** [INC-2026-0402-02](../dashboard/data/incidents.csv) — config push disabled idempotency-key check on retry worker; 1,240 duplicate charges over 6h26m.

### Trigger
- Dashboard alarm: `duplicate_charge_count > 50/day`, OR
- Customer support spike on "charged twice" tickets, OR
- Finance reconciliation flags > 100 records with two `payment.succeeded` events for same `(subscription_id, billing_period)`.

### Blast radius
- Bounded by the duration of the bug + retry concurrency. In INC-2026-0402, ~1,240 customers and ~$19,840 in dup charges over 6h26m.
- **Reputational risk is larger than the dollar amount** — customers lose trust faster from a dup charge than from a failed charge.
- Regulatory exposure: EU SCA, US CFPB, card-network chargeback rates.

### Detection
- **Primary:** Tier-0 dashboard → Executive view → "Duplicate charges per day" panel.
- **Secondary:** Card-network chargeback rate alarm (slow signal, hours-to-days delay).

### Owners
- **Primary:** Payments oncall.
- **Secondary:** Finance Recon.
- **Escalation:** Commerce TPM (this role); Customer Trust leadership notified at 100+ affected customers.

### Failure / recovery sequence

```mermaid
sequenceDiagram
    participant CFG as Config Push
    participant RW as Retry Worker
    participant PO as Payment Orch
    participant L as Ledger
    participant Mon as Monitoring
    participant OC as Oncall
    participant FIN as Finance

    CFG->>RW: deploy bad config (idempotency-check disabled)
    loop For each scheduled retry
        RW->>PO: capture without idem-key
        PO->>L: payment.succeeded
        Note over PO,L: Second event for same<br/>(sub_id, period) gets through
    end
    Mon->>OC: Page — dup_charge_count > 50
    OC->>RW: Hit kill-switch (stop retry worker)
    OC->>CFG: Roll back config
    OC->>FIN: Hand off affected customer list
    FIN->>FIN: Generate refund + comms batch
    FIN-->>L: Post correction entries
```

### Mitigation steps (in order)
1. **Stop the bleeding** — kill-switch on retry worker. Prevents new dup charges within seconds. (Faster than rollback.)
2. **Roll back** — revert config push.
3. **Quantify** — query ledger for `(sub_id, period)` pairs with > 1 success in the last 24h. This is the affected list.
4. **Refund + comms** — Finance triggers refund for each duplicate. Customer comms TPM sends apology email within 24h.
5. **Ledger correction** — post `corrects_entry_id` entries; do **not** mutate original entries.

### Recovery
- Retry worker stays off until idempotency-key contract is re-validated by a paired engineer.
- Refund job runs to completion; CX briefed on incoming customer queries.
- Ledger reconciliation green within 48h.

### Post-incident
- Action: **enforce idempotency at two layers** — orchestrator + provider. Defense in depth.
- Action: pre-deploy synthetic test that issues a deliberate retry duplicate; deploy fails if it isn't deduped.
- Action: dup-charge alarm threshold reduced from 100/day to 50/day.

---

## Runbook 3 — Partner billing file mismatch

**Last invoked:** [INC-2026-0422-03](../dashboard/data/incidents.csv) — T-Mobile entitlement file delivery delayed 7 days; reconciliation gap rose from 0.05% to 2.4%; $148k in dispute until reconciled.

### Trigger
- Reconciliation engine alert: `partner_mismatch_rate > 0.3%` for any partner for two consecutive days, OR
- Partner file not delivered within 6 hours of expected SFTP window, OR
- Schema validation failure on partner-supplied file.

### Blast radius
- **No customer-facing impact** when caught in time — entitlements remain live based on internal state.
- Revenue **recognition** lag: cannot bill the partner until reconciled.
- Partner relationship: repeated mismatches escalate to partner BD and account team.
- Audit risk: SOX-relevant for public reporting periods.

### Detection
- **Primary:** Tier-0 dashboard → Partner reconciliation → "Mismatch rate by partner."
- **Secondary:** Dollar exposure tile (R10 in the register).
- **Tertiary:** SFTP delivery monitor.

### Owners
- **Primary:** Partner Billing TPM (this role).
- **Secondary:** Finance Recon, partner-side billing contact.
- **Escalation:** Partner BD lead if mismatch persists > 3 days.

### Failure / recovery sequence

```mermaid
sequenceDiagram
    participant P as Partner (T-Mobile)
    participant V as Partner's Billing Vendor
    participant SFTP as SFTP Drop
    participant PS as Partner Billing Svc
    participant RE as Recon Engine
    participant TPM as Partner Billing TPM
    participant FIN as Finance

    P->>V: nightly entitlement export
    V--xSFTP: schema change → file held
    SFTP--xPS: no file at expected window
    PS->>RE: run recon with stale file
    RE->>TPM: page — mismatch > 0.3% (sev2)
    TPM->>P: contact partner-side ops
    P->>V: investigate hold
    V->>SFTP: deliver corrected file
    SFTP->>PS: file received
    PS->>RE: replay reconciliation
    RE-->>FIN: emit reconciled event
    FIN->>FIN: post deferred billing entry
```

### Mitigation steps (in order)
1. **Confirm scope** — which partner, which day(s), what's the dollar exposure on the dashboard?
2. **Verify customer impact** — entitlements should still be live based on internal state. If any subset is wrong, that becomes a sev1 (customer-facing).
3. **Reach partner ops** — use established escalation contact, not the BD relationship lead. Faster.
4. **Hold disputed records** — flag affected `(partner, date)` rows; do not push to finance ledger until resolved.
5. **Daily updates** — TPM owns daily standing comms to internal stakeholders until cleared.

### Recovery
- Re-run reconciliation against the corrected file.
- Post a **single batch** ledger entry covering the disputed days, referencing the resolution date.
- Mismatch rate green for 5 consecutive days before declaring fully resolved.

### Post-incident
- Action: define partner SLA for file delivery and add it to the contract for the next renewal cycle.
- Action: add second-source for high-volume partners — entitlement audit via real-time API where supported, in addition to nightly file.
- Action: update onboarding playbook for new partners with this scenario.
