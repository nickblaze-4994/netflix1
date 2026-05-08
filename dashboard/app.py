"""Tier-0 Commerce Resilience — operational dashboard.

Streamlit app that reads the CSVs produced by scripts/generate_mock_data.py
and renders four pages:

  - Exec view (SLO traffic lights + 30-day trends)
  - Payments deep-dive (provider breakdown, retry funnel, decline reasons)
  - Partner reconciliation (mismatch trend, top partners, dollar exposure)
  - Incidents (Tier-0 incident timeline with revenue impact)

Run: streamlit run dashboard/app.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

DATA_DIR = Path(__file__).resolve().parent / "data"

SLO_TARGETS = {
    "payment_success_rate": 0.995,
    "invoice_p95_latency_ms": 30_000,
    "retry_success_rate": 0.80,
    "duplicate_charge_rate": 0.00001,
    "partner_reconciliation_gap": 0.003,
}


@st.cache_data
def load() -> dict[str, pd.DataFrame]:
    frames = {}
    for name in ("payments", "invoices", "retries", "partner_billing", "incidents"):
        df = pd.read_csv(DATA_DIR / f"{name}.csv")
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"])
        frames[name] = df
    return frames


def slo_tile(label: str, value: float, target: float, fmt: str, higher_is_better: bool = True) -> None:
    if higher_is_better:
        ok = value >= target
    else:
        ok = value <= target
    color = "#1f9d55" if ok else "#c13030"
    status = "WITHIN SLO" if ok else "BREACH"
    target_str = fmt.format(target)
    value_str = fmt.format(value)
    st.markdown(
        f"""
        <div style="border-left:6px solid {color}; padding:0.6rem 0.9rem; background:#fafafa; border-radius:4px;">
            <div style="font-size:0.78rem; text-transform:uppercase; color:#666;">{label}</div>
            <div style="font-size:1.6rem; font-weight:600; color:{color};">{value_str}</div>
            <div style="font-size:0.75rem; color:#888;">target {target_str} · {status}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def page_exec(d: dict[str, pd.DataFrame]) -> None:
    st.title("Tier-0 Commerce — Executive view")
    st.caption("Last 30 days. Mock data. Anchored to 2026-05-08.")

    pay = d["payments"]
    inv = d["invoices"]
    ret = d["retries"]
    pb = d["partner_billing"]

    last_30 = pay["date"].max() - pd.Timedelta(days=30)
    pay30 = pay[pay["date"] > last_30]
    inv30 = inv[inv["date"] > last_30]
    ret30 = ret[ret["date"] > last_30]
    pb30 = pb[pb["date"] > last_30]

    psr = pay30["successes"].sum() / pay30["attempts"].sum()
    inv_p95 = inv30["p95_gen_latency_ms"].quantile(0.95)
    rsr = ret30["successes"].sum() / ret30["volume"].sum()
    dup_rate = inv30["duplicate_charge_count"].sum() / inv30["invoices_created"].sum()
    partner_gap = pb30["mismatch_count"].sum() / pb30["internal_active"].sum()

    c1, c2, c3 = st.columns(3)
    with c1:
        slo_tile("Payment success rate", psr, SLO_TARGETS["payment_success_rate"], "{:.3%}")
    with c2:
        slo_tile("Invoice gen p95 latency", inv_p95, SLO_TARGETS["invoice_p95_latency_ms"], "{:,.0f} ms", higher_is_better=False)
    with c3:
        slo_tile("Retry success rate", rsr, SLO_TARGETS["retry_success_rate"], "{:.1%}")

    c4, c5, c6 = st.columns(3)
    with c4:
        slo_tile("Duplicate charge rate", dup_rate, SLO_TARGETS["duplicate_charge_rate"], "{:.5%}", higher_is_better=False)
    with c5:
        slo_tile("Partner reconciliation gap", partner_gap, SLO_TARGETS["partner_reconciliation_gap"], "{:.3%}", higher_is_better=False)
    with c6:
        sev1_count = (d["incidents"]["severity"] == "SEV1").sum()
        slo_tile("SEV1 incidents (90d)", sev1_count, 1, "{:.0f}", higher_is_better=False)

    st.divider()
    st.subheader("Trends — 90 days")

    daily_psr = (
        pay.groupby("date")[["successes", "attempts"]]
        .sum()
        .assign(success_rate=lambda x: x["successes"] / x["attempts"])
        .reset_index()
    )
    fig = px.line(daily_psr, x="date", y="success_rate", title="Payment success rate")
    fig.add_hline(y=SLO_TARGETS["payment_success_rate"], line_dash="dash", annotation_text="SLO 99.5%")
    fig.update_yaxes(tickformat=".1%", range=[0.55, 1.0])
    st.plotly_chart(fig, use_container_width=True)

    fig2 = px.line(inv, x="date", y="duplicate_charge_count", title="Duplicate charges per day")
    fig2.update_traces(line_color="#c13030")
    st.plotly_chart(fig2, use_container_width=True)

    partner_daily = pb.groupby("date")[["mismatch_count", "internal_active"]].sum().reset_index()
    partner_daily["gap"] = partner_daily["mismatch_count"] / partner_daily["internal_active"]
    fig3 = px.line(partner_daily, x="date", y="gap", title="Partner reconciliation gap (all partners)")
    fig3.add_hline(y=SLO_TARGETS["partner_reconciliation_gap"], line_dash="dash", annotation_text="SLO 0.3%")
    fig3.update_yaxes(tickformat=".2%")
    st.plotly_chart(fig3, use_container_width=True)


def page_payments(d: dict[str, pd.DataFrame]) -> None:
    st.title("Payments deep-dive")
    pay = d["payments"]
    ret = d["retries"]

    st.subheader("Success rate by provider")
    by_provider = (
        pay.groupby(["date", "provider"])[["successes", "attempts"]]
        .sum()
        .assign(rate=lambda x: x["successes"] / x["attempts"])
        .reset_index()
    )
    fig = px.line(by_provider, x="date", y="rate", color="provider")
    fig.add_hline(y=0.99, line_dash="dash", annotation_text="per-provider SLO 99.0%")
    fig.update_yaxes(tickformat=".1%", range=[0.55, 1.0])
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Retry funnel — last 7 days")
    last_7 = ret["date"].max() - pd.Timedelta(days=7)
    funnel = (
        ret[ret["date"] > last_7]
        .groupby("attempt_number")[["volume", "successes"]]
        .sum()
        .reset_index()
    )
    funnel["attempt_label"] = funnel["attempt_number"].map(
        {1: "Attempt 1", 2: "Retry +1d", 3: "Retry +3d", 4: "Retry +7d"}
    )
    fig2 = go.Figure(
        go.Funnel(
            y=funnel["attempt_label"],
            x=funnel["volume"],
            textinfo="value+percent initial",
            marker={"color": ["#1f5fa0", "#3a83c4", "#5fa6dd", "#8fc3eb"]},
        )
    )
    fig2.update_layout(title="Volume entering each retry stage")
    st.plotly_chart(fig2, use_container_width=True)

    st.subheader("Provider attempt volume (90d)")
    provider_totals = pay.groupby("provider")[["attempts", "successes", "failures"]].sum().reset_index()
    provider_totals["failure_rate"] = provider_totals["failures"] / provider_totals["attempts"]
    st.dataframe(provider_totals, use_container_width=True, hide_index=True)


def page_partner(d: dict[str, pd.DataFrame]) -> None:
    st.title("Partner reconciliation")
    pb = d["partner_billing"]

    st.subheader("Mismatch rate by partner")
    pb["gap"] = pb["mismatch_count"] / pb["internal_active"]
    fig = px.line(pb, x="date", y="gap", color="partner")
    fig.add_hline(y=SLO_TARGETS["partner_reconciliation_gap"], line_dash="dash", annotation_text="SLO 0.3%")
    fig.update_yaxes(tickformat=".2%")
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Dollar exposure — last 30 days")
    last_30 = pb["date"].max() - pd.Timedelta(days=30)
    exposure = (
        pb[pb["date"] > last_30]
        .groupby("partner")[["dollar_exposure_usd", "mismatch_count"]]
        .sum()
        .sort_values("dollar_exposure_usd", ascending=False)
        .reset_index()
    )
    fig2 = px.bar(
        exposure,
        x="partner",
        y="dollar_exposure_usd",
        title="Cumulative dollar exposure by partner (30d)",
        color="dollar_exposure_usd",
        color_continuous_scale="Reds",
    )
    st.plotly_chart(fig2, use_container_width=True)

    st.subheader("Status today")
    latest = pb[pb["date"] == pb["date"].max()].copy()
    latest["gap_pct"] = (latest["mismatch_rate"] * 100).round(3).astype(str) + "%"
    st.dataframe(
        latest[["partner", "internal_active", "partner_reported_active", "mismatch_count", "gap_pct", "dollar_exposure_usd", "status"]],
        use_container_width=True,
        hide_index=True,
    )


def page_incidents(d: dict[str, pd.DataFrame]) -> None:
    st.title("Tier-0 incidents — 90 days")
    inc = d["incidents"].copy()
    inc["start_ts"] = pd.to_datetime(inc["start_ts"])
    inc["end_ts"] = pd.to_datetime(inc["end_ts"])
    inc = inc.sort_values("start_ts")

    summary = inc.groupby("severity").agg(count=("incident_id", "count"), revenue_usd=("revenue_impact_usd", "sum")).reset_index()
    cols = st.columns(len(summary))
    for i, row in summary.iterrows():
        with cols[i]:
            st.metric(f"{row['severity']} count (90d)", int(row["count"]), f"${int(row['revenue_usd']):,} impact")

    st.subheader("Timeline")
    fig = px.timeline(
        inc,
        x_start="start_ts",
        x_end="end_ts",
        y="severity",
        color="severity",
        hover_data=["title", "owner", "revenue_impact_usd", "mttr_min"],
        color_discrete_map={"SEV1": "#c13030", "SEV2": "#d97706", "SEV3": "#1f5fa0"},
    )
    fig.update_yaxes(categoryorder="array", categoryarray=["SEV3", "SEV2", "SEV1"])
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Incident detail")
    for _, row in inc.iterrows():
        with st.expander(f"[{row['severity']}] {row['title']}  —  {row['start_ts']:%Y-%m-%d}"):
            st.markdown(f"**Owner:** {row['owner']}")
            st.markdown(f"**Revenue impact:** ${row['revenue_impact_usd']:,}")
            st.markdown(f"**MTTD:** {row['mttd_min']} min · **MTTR:** {row['mttr_min']} min")
            st.markdown(f"**Description:** {row['description']}")
            st.markdown(f"**Related metrics:** `{row['related_metrics']}`")


PAGES = {
    "Executive view": page_exec,
    "Payments deep-dive": page_payments,
    "Partner reconciliation": page_partner,
    "Incidents": page_incidents,
}


def main() -> None:
    st.set_page_config(page_title="Commerce Resilience", layout="wide")
    st.sidebar.title("Commerce Resilience")
    st.sidebar.caption("Tier-0 subscription platform")
    choice = st.sidebar.radio("View", list(PAGES.keys()))
    st.sidebar.divider()
    st.sidebar.markdown(
        "**About** — portfolio piece for a Netflix Growth Commerce TPM role. "
        "All data is mock; incidents are illustrative. "
        "[See the architecture doc](https://github.com/) for the system this represents."
    )
    data = load()
    PAGES[choice](data)


if __name__ == "__main__":
    main()
