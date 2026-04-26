"""Phase 5 — Markdown report generators.

Reads the merged + scored datasets and produces:
    OPPORTUNITIES_TABLE.md  Master sortable table (all opportunities)
    SHORTLIST.md            Curated top N opportunities
    SALARY_TRENDS.md        Monthly + quarterly comp distribution
    COMPANIES.md            Per-company drilldown
    CONTACTS.md             Useful network connections, sorted by fit

All deterministic — same input → same Markdown.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median

from lnx import config
from lnx.pipeline import score as scoring


# ── Helpers ────────────────────────────────────────────────────

def _money(min_usd: float | None, max_usd: float | None) -> str:
    if min_usd is None and max_usd is None:
        return "—"
    if min_usd == max_usd or max_usd is None:
        return f"${int(min_usd or 0) // 1000}k"
    if min_usd is None:
        return f"≤ ${int(max_usd) // 1000}k"
    return f"${int(min_usd) // 1000}-{int(max_usd) // 1000}k"


def _ms_to_date(ms: int | None) -> str:
    if not ms:
        return "—"
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")


def _status_badge(status: str | None) -> str:
    return {
        "open_listed":         "🟢 OPEN",
        "open_other":          "🟡 OTHER",
        "stealth_or_no_site":  "⚪ STEALTH",
        "site_blocked":        "🟠 BLOCKED",
        "closed":              "🔴 CLOSED",
        "dead":                "☠ DEAD",
    }.get(status or "", "—")


# ── Master opportunities table ─────────────────────────────────

def write_opportunities_table(
    *,
    opportunities: list[dict],
    companies: list[dict],
    contacts: list[dict] | None,
    output: Path,
) -> Path:
    """Write OPPORTUNITIES_TABLE.md sorted by composite score DESC."""
    # § canonical_name preserves casing; lowercase the lookup key so
    # "Ether.fi" (company record) and "ether.fi" (opportunity record) match.
    company_index = {scoring.canonical_name(c.get("company") or "").lower(): c for c in companies}
    contacts = contacts or []
    contacts_by_company: dict[str, list[dict]] = defaultdict(list)
    for ct in contacts:
        comp = scoring.canonical_name(ct.get("current_company") or "").lower()
        if comp:
            contacts_by_company[comp].append(ct)

    rows = []
    for opp in opportunities:
        canon = scoring.canonical_name((opp.get("opportunity") or {}).get("company") or "").lower()
        co = company_index.get(canon, {})
        status = co.get("status") or "stealth_or_no_site"
        internal = len(contacts_by_company.get(canon, []))
        s = scoring.score_opportunity(opp, status=status, internal_contacts=internal)
        rows.append({
            "score": s,
            "opp": opp,
            "company": co,
            "internal_count": internal,
        })
    rows.sort(key=lambda r: r["score"], reverse=True)

    lines = [
        "# Opportunities — master ranking",
        "",
        f"_Generated {datetime.now(tz=timezone.utc).isoformat(timespec='seconds')}._",
        f"_Total: {len(rows)} opportunities. Sorted by composite score DESC._",
        "",
        "| Score | Status | Company | Tier | Comp | Role | Last contact | Recruiter | Internal | Gut feel |",
        "|------:|:------:|---------|-----:|------|------|:------------:|-----------|---------:|----------|",
    ]
    for row in rows:
        opp = row["opp"]
        o = opp.get("opportunity") or {}
        sc = opp.get("score") or {}
        ms = opp.get("messages") or {}
        person = opp.get("person") or {}
        comp_str = _money(o.get("comp_base_min_usd"), o.get("comp_base_max_usd"))
        if o.get("equity_or_tokens"):
            comp_str += " +🪙"
        lines.append(
            f"| {row['score']:.1f} "
            f"| {_status_badge(row['company'].get('status'))} "
            f"| {o.get('company') or '—'} "
            f"| {o.get('company_known_score') or 1} "
            f"| {comp_str} "
            f"| {o.get('role_title') or '—'} "
            f"| {_ms_to_date(ms.get('last_at'))} "
            f"| {person.get('name') or '—'} "
            f"| {row['internal_count']} "
            f"| {(sc.get('gut_feel') or '').replace('|', '/').strip()[:120]} |"
        )

    path = output / "OPPORTUNITIES_TABLE.md"
    path.write_text("\n".join(lines) + "\n")
    return path


# ── Shortlist ──────────────────────────────────────────────────

def write_shortlist(
    *,
    opportunities: list[dict],
    companies: list[dict],
    contacts: list[dict] | None,
    output: Path,
) -> Path:
    """Top N highest-money active-or-likely opportunities."""
    s_cfg = config.scoring()
    max_n = s_cfg["shortlist"]["max_entries"]
    min_score = s_cfg["shortlist"]["min_score"]

    # § canonical_name preserves casing; lowercase the lookup key so
    # "Ether.fi" (company record) and "ether.fi" (opportunity record) match.
    company_index = {scoring.canonical_name(c.get("company") or "").lower(): c for c in companies}
    contacts = contacts or []
    contacts_by_company: dict[str, list[dict]] = defaultdict(list)
    for ct in contacts:
        comp = scoring.canonical_name(ct.get("current_company") or "").lower()
        if comp:
            contacts_by_company[comp].append(ct)

    rows = []
    for opp in opportunities:
        canon = scoring.canonical_name((opp.get("opportunity") or {}).get("company") or "").lower()
        co = company_index.get(canon, {})
        status = co.get("status") or "stealth_or_no_site"
        if status in ("dead", "closed"):
            continue
        internal = len(contacts_by_company.get(canon, []))
        s = scoring.score_opportunity(opp, status=status, internal_contacts=internal)
        if s < min_score:
            continue
        rows.append({"score": s, "opp": opp, "company": co, "internal_count": internal})

    rows.sort(key=lambda r: (
        -((r["opp"].get("opportunity") or {}).get("comp_base_max_usd") or 0),
        -r["score"],
    ))
    rows = rows[:max_n]

    lines = [
        "# Shortlist — top opportunities",
        "",
        f"_Generated {datetime.now(tz=timezone.utc).isoformat(timespec='seconds')}._",
        f"_{len(rows)} entries (max {max_n}, min score {min_score}). Sorted by max comp DESC._",
        "",
        "| # | Status | Company | Comp | Role | What you'd build | Internal | Recruiter |",
        "|--:|:------:|---------|------|------|-------------------|---------:|-----------|",
    ]
    for i, row in enumerate(rows, 1):
        opp = row["opp"]
        o = opp.get("opportunity") or {}
        person = opp.get("person") or {}
        comp_str = _money(o.get("comp_base_min_usd"), o.get("comp_base_max_usd"))
        if o.get("equity_or_tokens"):
            comp_str += " +🪙"
        lines.append(
            f"| {i} "
            f"| {_status_badge(row['company'].get('status'))} "
            f"| {o.get('company') or '—'} "
            f"| {comp_str} "
            f"| {o.get('role_title') or '—'} "
            f"| {(row['company'].get('what_youd_build') or '').replace('|', '/').strip()[:120]} "
            f"| {row['internal_count']} "
            f"| {person.get('name') or '—'} |"
        )

    path = output / "SHORTLIST.md"
    path.write_text("\n".join(lines) + "\n")
    return path


# ── Salary trends ──────────────────────────────────────────────

def write_salary_trends(*, opportunities: list[dict], output: Path) -> Path:
    """Monthly + quarterly comp distribution."""
    by_month: dict[str, list[float]] = defaultdict(list)
    by_quarter: dict[str, list[float]] = defaultdict(list)
    for opp in opportunities:
        o = opp.get("opportunity") or {}
        money = o.get("comp_base_max_usd") or o.get("comp_base_min_usd")
        if not money:
            continue
        ts = (opp.get("messages") or {}).get("last_at") or 0
        if not ts:
            continue
        d = datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
        m_key = d.strftime("%Y-%m")
        q_key = f"{d.year}-Q{((d.month - 1) // 3) + 1}"
        by_month[m_key].append(float(money))
        by_quarter[q_key].append(float(money))

    def _stats(values: list[float]) -> tuple[str, str, str, int]:
        if not values:
            return ("—", "—", "—", 0)
        return (
            f"${int(min(values)) // 1000}k",
            f"${int(max(values)) // 1000}k",
            f"${int(median(values)) // 1000}k",
            len(values),
        )

    lines = [
        "# Salary trends",
        "",
        f"_Generated {datetime.now(tz=timezone.utc).isoformat(timespec='seconds')}._",
        "",
        "## Monthly",
        "",
        "| Month | Min | Max | Median | N |",
        "|-------|-----|-----|--------|--:|",
    ]
    for m_key in sorted(by_month):
        lo, hi, med, n = _stats(by_month[m_key])
        lines.append(f"| {m_key} | {lo} | {hi} | {med} | {n} |")

    lines += ["", "## Quarterly", "", "| Quarter | Min | Max | Median | N |", "|---------|-----|-----|--------|--:|"]
    for q_key in sorted(by_quarter):
        lo, hi, med, n = _stats(by_quarter[q_key])
        lines.append(f"| {q_key} | {lo} | {hi} | {med} | {n} |")

    if by_month:
        all_values = [v for vs in by_month.values() for v in vs]
        lines += [
            "",
            "## Overall",
            "",
            f"- Mean:   ${int(mean(all_values)) // 1000}k",
            f"- Median: ${int(median(all_values)) // 1000}k",
            f"- N:      {len(all_values)}",
        ]

    path = output / "SALARY_TRENDS.md"
    path.write_text("\n".join(lines) + "\n")
    return path


# ── Companies ──────────────────────────────────────────────────

def write_companies(
    *,
    opportunities: list[dict],
    companies: list[dict],
    contacts: list[dict] | None,
    output: Path,
) -> Path:
    """Per-company drilldown."""
    contacts = contacts or []
    opps_by_company: dict[str, list[dict]] = defaultdict(list)
    for opp in opportunities:
        canon = scoring.canonical_name((opp.get("opportunity") or {}).get("company") or "").lower()
        if canon:
            opps_by_company[canon].append(opp)

    contacts_by_company: dict[str, list[dict]] = defaultdict(list)
    for ct in contacts:
        canon = scoring.canonical_name(ct.get("current_company") or "").lower()
        if canon:
            contacts_by_company[canon].append(ct)

    lines = ["# Companies", ""]
    for co in sorted(companies, key=lambda c: -(c.get("tier") or 0)):
        canon = scoring.canonical_name(co.get("company") or "").lower()
        if not canon:
            continue
        opps = opps_by_company.get(canon, [])
        cts = contacts_by_company.get(canon, [])
        lines += [
            f"## {co.get('company') or canon}  {_status_badge(co.get('status'))}",
            "",
            f"- Tier: {co.get('tier') or 1}",
            f"- Homepage: {co.get('homepage') or '—'}",
            f"- Careers: {co.get('careers_url') or '—'}",
            f"- What they do: {co.get('what_they_do') or '—'}",
            f"- What you'd build: {co.get('what_youd_build') or '—'}",
            "",
        ]
        if co.get("open_roles"):
            lines.append("**Open roles:**")
            for role in co["open_roles"]:
                v = "✓" if role.get("verified") else "?"
                u = role.get("url") or ""
                lines.append(f"- [{v}] {role.get('title') or '—'}{(' — ' + u) if u else ''}")
            lines.append("")
        if opps:
            lines.append("**Pitches received:**")
            for opp in opps:
                p = opp.get("person") or {}
                o = opp.get("opportunity") or {}
                ts = _ms_to_date((opp.get("messages") or {}).get("last_at"))
                lines.append(
                    f"- {ts} — {p.get('name') or '—'} ({p.get('type') or '—'}): "
                    f"{o.get('role_title') or '—'} {_money(o.get('comp_base_min_usd'), o.get('comp_base_max_usd'))}"
                )
            lines.append("")
        if cts:
            lines.append("**Internal contacts:**")
            for ct in cts:
                lines.append(
                    f"- {ct.get('name')} — {ct.get('current_title') or '—'}  (fit {ct.get('fit_score_0_10') or 0})"
                )
            lines.append("")

    path = output / "COMPANIES.md"
    path.write_text("\n".join(lines) + "\n")
    return path


# ── Contacts ───────────────────────────────────────────────────

def write_contacts(*, contacts: list[dict], output: Path) -> Path:
    """Useful network connections, sorted by fit DESC."""
    rows = sorted(
        (ct for ct in contacts if ct.get("category") not in ("dead_lead", "low_signal")),
        key=lambda ct: -(ct.get("fit_score_0_10") or 0),
    )
    lines = [
        "# Useful contacts",
        "",
        f"_Generated {datetime.now(tz=timezone.utc).isoformat(timespec='seconds')}._",
        f"_{len(rows)} contacts._",
        "",
        "| Fit | Category | Name | Title @ Company | Tier | Tags | Outbound pathway |",
        "|----:|----------|------|-----------------|-----:|------|------------------|",
    ]
    for ct in rows:
        co = ct.get("current_company") or "—"
        title = ct.get("current_title") or "—"
        lines.append(
            f"| {ct.get('fit_score_0_10') or 0} "
            f"| {ct.get('category') or '—'} "
            f"| {ct.get('name') or '—'} "
            f"| {title} @ {co} "
            f"| {ct.get('current_company_tier') or 1} "
            f"| {', '.join(ct.get('expertise_tags') or [])[:60]} "
            f"| {(ct.get('outbound_pathway') or '').replace('|', '/').strip()[:80]} |"
        )

    path = output / "CONTACTS.md"
    path.write_text("\n".join(lines) + "\n")
    return path


# ── All-in-one ─────────────────────────────────────────────────

def write_all(
    *,
    opportunities: list[dict],
    companies: list[dict],
    contacts: list[dict] | None,
    output: Path,
) -> dict[str, Path]:
    output.mkdir(parents=True, exist_ok=True)
    contacts = contacts or []
    return {
        "opportunities_table": write_opportunities_table(
            opportunities=opportunities, companies=companies, contacts=contacts, output=output
        ),
        "shortlist": write_shortlist(
            opportunities=opportunities, companies=companies, contacts=contacts, output=output
        ),
        "salary_trends": write_salary_trends(opportunities=opportunities, output=output),
        "companies": write_companies(
            opportunities=opportunities, companies=companies, contacts=contacts, output=output
        ),
        "contacts": write_contacts(contacts=contacts, output=output),
    }
