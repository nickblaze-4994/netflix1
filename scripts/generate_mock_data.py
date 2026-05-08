"""Generate mock data for the Tier-0 commerce dashboard.

Produces 90 days of daily metrics across payments, invoices, retries,
partner billing, plus an incidents table with three anchor Tier-0 events
that the runbooks reference. Deterministic via seed=42.

Run: python scripts/generate_mock_data.py
Outputs: dashboard/data/{payments,invoices,retries,partner_billing,incidents}.csv
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

SEED = 42
END_DATE = date(2026, 5, 7)
DAYS = 90
START_DATE = END_DATE - timedelta(days=DAYS - 1)

OUT_DIR = Path(__file__).resolve().parent.parent / "dashboard" / "data"

PROVIDERS = [
    ("stripe", 0.60),
    ("adyen", 0.30),
    ("inapp", 0.10),
]
PARTNERS = ["T-Mobile", "Comcast", "Verizon", "Sky UK", "Telmex"]


@dataclass(frozen=True)
class Incident:
    incident_id: str
    start: datetime
    end: datetime
    severity: str
    title: str
    description: str
    revenue_impact_usd: int
    mttd_min: int
    mttr_min: int
    owner: str
    related_metrics: str


INCIDENTS: list[Incident] = [
    Incident(
        "INC-2026-0315-01",
        datetime(2026, 3, 15, 14, 5),
        datetime(2026, 3, 15, 17, 32),
        "SEV1",
        "Stripe US-East regional outage — payment success rate collapsed",
        "Stripe US-East had a 3h27m outage. Circuit breaker tripped at minute 12; "
        "fail-over to Adyen was partial because routing rules excluded card BINs "
        "issued by 4 large US banks. Net: ~38% of charge attempts failed during the window.",
        412_000,
        12,
        207,
        "Payments oncall + Commerce SRE",
        "payment_success_rate, retry_volume",
    ),
    Incident(
        "INC-2026-0402-02",
        datetime(2026, 4, 2, 9, 14),
        datetime(2026, 4, 2, 15, 40),
        "SEV1",
        "Retry-worker bug caused 1.2k duplicate charges",
        "A bad config push made the retry worker ignore its idempotency-key store for "
        "6h26m. ~1,240 subscribers were charged twice for the April billing period. "
        "Detected by the dup-charge alarm on (subscription_id, billing_period).",
        86_500,
        38,
        388,
        "Payments oncall + Finance Recon",
        "duplicate_charge_count, retry_success_rate",
    ),
    Incident(
        "INC-2026-0422-03",
        datetime(2026, 4, 22, 0, 0),
        datetime(2026, 4, 28, 23, 59),
        "SEV2",
        "T-Mobile partner billing file delivery delayed 7 days",
        "T-Mobile's nightly entitlement file was held by their billing vendor due to "
        "a schema change on their side. Reconciliation gap climbed from 0.05% to 2.4% "
        "before manual recon. No customer-facing impact (entitlements remained live), "
        "but $148k was in dispute until reconciled.",
        148_200,
        720,
        9_360,
        "Partner Billing TPM + Finance",
        "partner_mismatch_rate, partner_dollar_exposure",
    ),
    Incident(
        "INC-2026-0228-04",
        datetime(2026, 2, 28, 3, 12),
        datetime(2026, 2, 28, 4, 5),
        "SEV3",
        "Invoice service GC pause spiked p95 generation latency",
        "JVM GC tuning regression after dependency bump. p95 invoice gen latency rose "
        "from 9s to 41s for 53 minutes. No revenue impact; flagged by SLO breach alert.",
        0,
        4,
        53,
        "Invoicing oncall",
        "invoice_p95_latency_ms",
    ),
    Incident(
        "INC-2026-0510-05",
        datetime(2026, 5, 4, 22, 10),
        datetime(2026, 5, 4, 22, 48),
        "SEV3",
        "Adyen 3DS challenge spike caused brief decline cluster in EU",
        "Adyen rolled out a stricter 3DS challenge ruleset in EU; success rate in EU "
        "dropped from 98.1% to 91.4% for 38 minutes before our risk team negotiated a rollback.",
        21_400,
        9,
        38,
        "Payments oncall + Risk",
        "payment_success_rate_eu",
    ),
]


def date_range() -> list[date]:
    return [START_DATE + timedelta(days=i) for i in range(DAYS)]


def seasonality(d: date) -> float:
    """Light weekly pattern: weekends ~3% lower volume, paydays slight bump."""
    weekday = d.weekday()
    base = 1.0
    if weekday in (5, 6):
        base *= 0.97
    if d.day in (1, 15):
        base *= 1.04
    return base


def in_incident(d: date, inc: Incident) -> bool:
    return inc.start.date() <= d <= inc.end.date()


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"wrote {len(rows):>5} rows  {path.relative_to(path.parent.parent.parent)}")


def gen_payments(rng: random.Random) -> list[list]:
    rows: list[list] = []
    for d in date_range():
        season = seasonality(d)
        for provider, share in PROVIDERS:
            base_attempts = int(1100 * share * season * rng.uniform(0.95, 1.05))
            base_success = 0.996 if provider == "stripe" else (0.987 if provider == "adyen" else 0.978)

            failure_rate = 1.0 - base_success

            if provider == "stripe" and in_incident(d, INCIDENTS[0]):
                failure_rate = 0.38
            if provider == "adyen" and in_incident(d, INCIDENTS[4]):
                failure_rate = 0.062

            attempts = base_attempts
            failures = int(attempts * failure_rate)
            successes = attempts - failures
            avg_latency_ms = int(rng.uniform(180, 320))
            if provider == "stripe" and in_incident(d, INCIDENTS[0]):
                avg_latency_ms = int(rng.uniform(2200, 4500))

            retry_volume = int(failures * rng.uniform(0.85, 0.95))
            retry_success = int(retry_volume * rng.uniform(0.78, 0.86))
            if in_incident(d, INCIDENTS[1]) and provider == "stripe":
                retry_success = int(retry_volume * 0.48)

            rows.append([
                d.isoformat(), provider, attempts, successes, failures,
                round(failures / attempts, 5),
                avg_latency_ms, retry_volume, retry_success,
            ])
    return rows


def gen_invoices(rng: random.Random) -> list[list]:
    rows: list[list] = []
    for d in date_range():
        season = seasonality(d)
        created = int(2200 * season * rng.uniform(0.97, 1.03))
        failed = int(created * rng.uniform(0.001, 0.004))
        p95_ms = int(rng.uniform(7500, 11_500))
        if in_incident(d, INCIDENTS[3]):
            p95_ms = 41_000
        dup_count = 0
        dup_dollars = 0
        if in_incident(d, INCIDENTS[1]):
            dup_count = 1_240
            dup_dollars = 19_840
        else:
            dup_count = rng.randint(0, 3)
            dup_dollars = dup_count * rng.randint(12, 22)
        rows.append([
            d.isoformat(), created, failed, p95_ms, dup_count, dup_dollars,
        ])
    return rows


def gen_retries(rng: random.Random) -> list[list]:
    """Retry funnel by attempt number (1..4)."""
    rows: list[list] = []
    for d in date_range():
        for attempt_no in (1, 2, 3, 4):
            base_volume = {1: 950, 2: 410, 3: 180, 4: 70}[attempt_no]
            base_success = {1: 0.42, 2: 0.31, 3: 0.22, 4: 0.14}[attempt_no]
            volume = int(base_volume * seasonality(d) * rng.uniform(0.9, 1.1))
            if in_incident(d, INCIDENTS[0]):
                volume = int(volume * 2.6)
                base_success *= 0.55
            successes = int(volume * base_success)
            rows.append([
                d.isoformat(), attempt_no, volume, successes, volume - successes,
            ])
    return rows


def gen_partner_billing(rng: random.Random) -> list[list]:
    rows: list[list] = []
    for d in date_range():
        for p in PARTNERS:
            internal = int(rng.uniform(180_000, 820_000))
            base_mismatch = rng.uniform(0.0001, 0.0009)
            if p == "T-Mobile" and in_incident(d, INCIDENTS[2]):
                gap_pct = 0.024
            else:
                gap_pct = base_mismatch
            mismatch = int(internal * gap_pct)
            partner_reported = internal - mismatch + rng.randint(-50, 50)
            arpu = rng.uniform(11.5, 16.5)
            dollar_exposure = round(mismatch * arpu, 2)
            status = "ok"
            if gap_pct > 0.01:
                status = "breach"
            elif gap_pct > 0.003:
                status = "warning"
            rows.append([
                d.isoformat(), p, partner_reported, internal,
                mismatch, round(gap_pct, 5), dollar_exposure, status,
            ])
    return rows


def gen_incidents() -> list[list]:
    rows: list[list] = []
    for inc in INCIDENTS:
        rows.append([
            inc.incident_id,
            inc.start.isoformat(timespec="minutes"),
            inc.end.isoformat(timespec="minutes"),
            inc.severity,
            inc.title,
            inc.description,
            inc.revenue_impact_usd,
            inc.mttd_min,
            inc.mttr_min,
            inc.owner,
            inc.related_metrics,
        ])
    return rows


def main() -> None:
    rng = random.Random(SEED)

    write_csv(
        OUT_DIR / "payments.csv",
        ["date", "provider", "attempts", "successes", "failures",
         "failure_rate", "avg_latency_ms", "retry_volume", "retry_success_count"],
        gen_payments(rng),
    )
    write_csv(
        OUT_DIR / "invoices.csv",
        ["date", "invoices_created", "invoices_failed", "p95_gen_latency_ms",
         "duplicate_charge_count", "duplicate_charge_dollars"],
        gen_invoices(rng),
    )
    write_csv(
        OUT_DIR / "retries.csv",
        ["date", "attempt_number", "volume", "successes", "failures"],
        gen_retries(rng),
    )
    write_csv(
        OUT_DIR / "partner_billing.csv",
        ["date", "partner", "partner_reported_active", "internal_active",
         "mismatch_count", "mismatch_rate", "dollar_exposure_usd", "status"],
        gen_partner_billing(rng),
    )
    write_csv(
        OUT_DIR / "incidents.csv",
        ["incident_id", "start_ts", "end_ts", "severity", "title", "description",
         "revenue_impact_usd", "mttd_min", "mttr_min", "owner", "related_metrics"],
        gen_incidents(),
    )


if __name__ == "__main__":
    main()
