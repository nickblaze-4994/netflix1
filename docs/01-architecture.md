# Architecture — Tier-0 Subscription Commerce Platform

This document describes the system surface a Growth Commerce Platform TPM would own at a Netflix-scale subscription business: the services, the events that flow between them, the SLOs that define "healthy," and the contracts engineering and finance both depend on.

It is the **shared mental model** the rest of this portfolio refers back to. The risk register cites these services by name; the dashboard's metrics map 1:1 to the SLOs in this document; the executive summary's recommendations are scoped to this surface area.

---

## 1. Service map

```mermaid
graph LR
    subgraph Client[Client surfaces]
        Web[Web / TV / Mobile]
        Partner[Partner portals & MVPDs]
    end

    subgraph Edge
        APIGW[API Gateway / Edge Auth]
    end

    subgraph CommerceCore[Commerce Core]
        Membership[Membership / Identity]
        Plans[Plans & Pricing]
        SubSM[Subscription State Machine]
        Invoice[Invoice Service]
        PayOrch[Payment Orchestration]
        Retry[Retry / Dunning]
        Entitle[Entitlement Service]
    end

    subgraph Adapters[Provider Adapters]
        Stripe[Stripe Adapter]
        Adyen[Adyen Adapter]
        InApp[Apple / Google IAP]
    end

    subgraph PartnerB2B[Partner Billing]
        PartnerSvc[Partner Billing Service]
        Recon[Reconciliation Engine]
    end

    subgraph DataPlane[Data Plane]
        Bus[(Event Bus)]
        Ledger[(Revenue Ledger — event-sourced)]
        DW[(Data Warehouse)]
        Obs[Observability / SLO Engine]
    end

    Web --> APIGW
    Partner --> APIGW
    APIGW --> Membership
    APIGW --> Plans
    APIGW --> SubSM
    SubSM --> Invoice
    Invoice --> PayOrch
    PayOrch --> Stripe
    PayOrch --> Adyen
    PayOrch --> InApp
    PayOrch --> Retry
    Retry --> PayOrch
    SubSM --> Entitle
    Partner --> PartnerSvc
    PartnerSvc --> Recon
    Recon --> Ledger

    PayOrch --> Bus
    Invoice --> Bus
    SubSM --> Bus
    PartnerSvc --> Bus
    Bus --> Ledger
    Bus --> DW
    Bus --> Obs
```

### Service responsibilities (concise)

| Service | Owns | Why it's Tier-0 |
|---|---|---|
| Membership / Identity | Account, profile, auth | Every commerce action requires identity resolution. |
| Plans & Pricing | Plan catalog, pricing rules, regional offers, A/B tests | A bad pricing push hits 100% of new signups instantly. |
| Subscription State Machine | Lifecycle: trial → active → grace → cancelled | Source of truth for "are you a customer right now?" |
| Invoice | Period close, invoice generation, tax | Legal/regulatory artifact; cannot fail silently. |
| Payment Orchestration | Provider routing, idempotency, retries hand-off | Single choke-point for revenue capture. |
| Provider Adapters | Stripe / Adyen / IAP normalization | Isolates provider failure from the orchestrator. |
| Retry / Dunning | Smart retry schedule, customer comms | Recovers ~80% of soft declines; bug here = dup charges. |
| Entitlement | "Can this account stream right now?" | Customer-perceived outage if it lags subscription state. |
| Partner Billing | MVPD/telco bundle billing files | B2B revenue stream, slow-failure mode. |
| Reconciliation Engine | Two-way recon between internal and partner views | Detects revenue leakage. |
| Revenue Ledger | Append-only event-sourced ledger | Source of truth for finance + auditors. |
| Event Bus | Durable, replayable, partitioned | Decouples services; enables replay during recovery. |
| Observability / SLO Engine | Metrics, traces, SLO burn rate alerts | If we can't see it, we can't run it. |

---

## 2. Key flows

### 2.1 New signup → entitlement live

```mermaid
sequenceDiagram
    participant U as User
    participant GW as API Gateway
    participant SM as Subscription SM
    participant INV as Invoice
    participant PO as Payment Orch
    participant PR as Provider (Stripe)
    participant ENT as Entitlement
    participant L as Ledger

    U->>GW: POST /subscribe (plan, payment_method)
    GW->>SM: create subscription (state=PENDING_PAYMENT)
    SM->>INV: generate first invoice
    INV->>PO: charge(invoice_id, idempotency_key)
    PO->>PR: authorize + capture
    PR-->>PO: success
    PO->>L: emit payment.succeeded
    PO-->>SM: paid
    SM->>ENT: activate entitlement
    ENT-->>U: streaming enabled
    SM->>L: emit subscription.activated
```

### 2.2 Recurring renewal with provider failover

```mermaid
sequenceDiagram
    participant SM as Subscription SM
    participant INV as Invoice
    participant PO as Payment Orch
    participant S as Stripe Adapter
    participant A as Adyen Adapter
    participant R as Retry/Dunning

    SM->>INV: period close → generate invoice
    INV->>PO: charge(invoice, idem_key)
    PO->>S: capture
    S--xPO: 503 / circuit open
    PO->>A: capture (failover, same idem_key family)
    A-->>PO: success
    PO-->>SM: paid
    Note over PO,R: If both providers fail,<br/>schedule smart retry (T+1d, T+3d, T+7d)
```

### 2.3 Partner billing reconciliation (nightly)

```mermaid
sequenceDiagram
    participant P as Partner (e.g. T-Mobile)
    participant PS as Partner Billing Svc
    participant RE as Recon Engine
    participant L as Ledger
    participant TPM as Partner Billing TPM

    P->>PS: nightly entitlement file (SFTP)
    PS->>RE: load partner-reported actives
    RE->>L: read internal actives (event-sourced)
    RE->>RE: diff + classify (missing, extra, churned)
    alt gap < 0.3%
        RE->>L: emit partner.billing.reconciled (status=ok)
    else gap >= 0.3%
        RE->>TPM: page (sev2)
        RE->>L: emit partner.billing.reconciled (status=warning)
    end
```

---

## 3. SLOs

These are the metrics the dashboard renders. Each has a target, a measurement window, and an owning team. SLO breach triggers a documented response in the risk register.

| Metric | Target | Window | Measured | Owner |
|---|---|---|---|---|
| Payment success rate (overall) | ≥ 99.5% | rolling 1h | successes / attempts | Payments |
| Payment success rate per provider | ≥ 99.0% | rolling 1h | per-provider successes / attempts | Payments |
| Invoice generation p95 latency | < 30s | rolling 1h | end-to-end period-close to invoice issued | Invoicing |
| Retry success rate | ≥ 80% | 7-day window | retries that ultimately succeed | Payments |
| Duplicate charge rate | < 0.001% | 24h | dup charges / total charges | Payments + Finance |
| Partner reconciliation gap | < 0.3% per partner per day | nightly | abs(internal − partner) / internal | Partner Billing |
| Entitlement activation latency | p95 < 5s | rolling 1h | payment.succeeded → entitlement.live | Entitlement |
| Tier-0 incident MTTR | < 60 min for SEV1 | quarterly | end_ts − start_ts | Commerce SRE |

---

## 4. Data contracts

The event bus is the integration point. These five events are the **load-bearing** ones — every dashboard, alert, and reconciliation reads from them.

| Event | Producers | Critical fields | Why it matters |
|---|---|---|---|
| `payment.attempted` | Payment Orch | `attempt_id`, `subscription_id`, `provider`, `idempotency_key`, `amount`, `currency` | Foundation of payment success rate; idempotency key prevents dup-charge. |
| `payment.succeeded` | Payment Orch | `attempt_id`, `provider`, `captured_at`, `ledger_entry_id` | Triggers entitlement activation and ledger posting. |
| `payment.failed` | Payment Orch | `attempt_id`, `failure_reason`, `provider_decline_code`, `next_retry_at` | Drives retry/dunning and risk reason histograms. |
| `subscription.renewed` | Subscription SM | `subscription_id`, `period_id`, `mrr_delta` | Closes the billing period; finance recognizes revenue. |
| `partner.billing.reconciled` | Recon Engine | `partner`, `date`, `internal_active`, `partner_active`, `gap_pct`, `dollar_exposure` | The signal that B2B revenue matches between us and the partner. |

### Contract rules

- Every payment-related event carries an `idempotency_key` derived from `(subscription_id, billing_period_id)`. The orchestrator and ledger both dedupe on this. **Removing this guarantee is how duplicate charges happen** (see [risk register §runbook 2](02-risk-register.md#runbook-2-duplicate-charge-from-retry-storm)).
- The ledger is append-only. Corrections are new entries with a `corrects_entry_id` reference, never mutations.
- Schema changes to bus events are additive-only and gated behind a registry. Breaking changes require a 30-day deprecation window.

---

## 5. What's intentionally *not* in this diagram

- **Tax engine, fraud/risk, comms (email/push), CRM, customer support tooling.** They exist and matter, but they're not Tier-0 for revenue capture and would dilute the picture.
- **Multi-region failover topology.** Real prod has active-active across regions; the diagram collapses that to keep the service map readable.
- **Contract testing, schema registry, deployment pipelines.** Captured implicitly under "additive-only schema changes" but a real architecture review would dedicate a section to each.

The goal of this document is to draw a circle around the surface area a Tier-0 commerce TPM owns — broad enough to show systems thinking, narrow enough that the rest of the portfolio (risks, dashboard, exec summary) can deliver concrete signal against it.
