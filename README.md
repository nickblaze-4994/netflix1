# Tier-0 Subscription Commerce Resilience Program

A portfolio piece for a Netflix Growth Commerce Platform TPM role. It's structured as a **case study** of how I'd run a resilience program for a Netflix-scale subscription commerce platform — anchored by an interactive dashboard that demonstrates the metrics and incident impact a TPM in this role would actually own.

It is intentionally not a "I built a payment app." Programs at this level are won and lost on systems thinking, risk awareness, exec writing, and cross-functional execution — and that's what this repo demonstrates.

---

## What's inside

| Doc | What it shows |
|---|---|
| [docs/01-architecture.md](docs/01-architecture.md) | Tier-0 service map, three key sequence flows, SLO table, event-bus contracts |
| [docs/02-risk-register.md](docs/02-risk-register.md) | Top-10 risk register + three deep failure runbooks (provider outage, dup-charge retry storm, partner billing mismatch) |
| [docs/03-executive-summary.md](docs/03-executive-summary.md) | One-page exec brief: 90-day incident impact, 8-week program proposal, tradeoffs, next steps |
| [dashboard/app.py](dashboard/app.py) | Streamlit dashboard — exec SLO view, payments deep-dive, partner reconciliation, incident timeline |

All architecture and runbook diagrams are rendered as Mermaid in-line, so they display directly on GitHub.

---

## Run the dashboard locally

```bash
cd dashboard
python3 -m venv ../.venv
../.venv/bin/pip install -r requirements.txt
../.venv/bin/streamlit run app.py
```

Open [http://localhost:8501](http://localhost:8501). The CSVs in `dashboard/data/` are committed, so you can run it directly without regenerating data.

To regenerate the mock data with the same seed:

```bash
../.venv/bin/python ../scripts/generate_mock_data.py
```

---

## How to read this

The fastest path through the repo, in the order it's designed to be read:

1. **README** (you're here) — 1 minute.
2. **Executive summary** — 90 seconds. This is the artifact a VP would skim first.
3. **Architecture** — 5 minutes. The shared mental model the rest of the docs reference.
4. **Dashboard** — 5 minutes interactive. Pages map 1:1 to the SLOs in the architecture doc.
5. **Risk register + runbooks** — 5–10 minutes. Skim the top-10 table, then read whichever of the three runbooks interests you.

Total: ~20 minutes for a thorough read.

---

## What's mock vs. real

- **Mock:** all data, all incidents, all dollar amounts. The mock data generator (`scripts/generate_mock_data.py`) produces 90 days of realistic-looking metrics with three intentionally injected Tier-0 incidents that the runbooks reference. Anchored to 2026-05-08.
- **Real:** the architecture, the failure-mode reasoning, the SLO targets, the runbook structure, and the program-management approach. These reflect how a Tier-0 commerce platform is actually run — what changes between companies is the names of the services and the specific dollar thresholds, not the shape of the work.

---

## Why this matches the role

The role wants a TPM who can lead engineering-heavy programs across subscription, pricing, invoicing, payments, and partner flows, with strong emphasis on Tier-0 resilience and executive communication. This portfolio maps directly:

- **Growth Commerce surface area** → the architecture covers membership, plans/pricing, invoicing, payment orchestration, partner billing, ledger.
- **Tier-0 resilience** → three failure runbooks span external dependency, internal logic, and B2B reconciliation failure modes.
- **Cross-functional execution** → the program in the exec summary names workstreams, owners, allocations, and milestones.
- **Technical communication** → exec summary, runbooks, and architecture are written for three different audiences (VP, on-call engineer, peer TPM) to demonstrate range.
- **Backend partnership** → SLOs, event contracts, idempotency rules, and post-incident hardening actions show I can hold my end of an engineering conversation.
