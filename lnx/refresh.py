"""Top-level pipeline orchestrator — `lnx refresh`.

The orchestrator runs the deterministic phases (1, 5) directly. For LLM-driven
phases (2, 3, 4) it prepares per-batch inputs + prompts and prints a clear
"PHASE N NEEDS AGENTS" marker, then exits. The user's Claude session sees the
marker, dispatches sub-agents to read each prompt file and write the matching
output.json, and re-runs `lnx refresh --phase=N+1` to continue.

Phase mapping:
  1   extract     — pull raw LinkedIn data        (Python)
  2   classify    — opportunities                  (sub-agents)
  3   contacts    — useful contacts                (sub-agents)
  4   research    — companies + careers pages      (sub-agents)
  5   score       — dedup, score, generate reports (Python)

Use --phase=N to run a single phase. --phase=2,3 to run multiple.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from lnx.api import LinkedInClient
from lnx.pipeline import batch as batch_mod, extract, merge, report, score


def _print_section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}", flush=True)


def _print_agent_marker(phase: int, prompts: list[Path]) -> None:
    print(f"\n{'~' * 70}")
    print(f"  PHASE {phase} NEEDS AGENTS — {len(prompts)} batches prepared")
    print(f"{'~' * 70}")
    print("Dispatch one sub-agent per prompt file. Each agent should:")
    print("  1. Read its prompt at the listed path")
    print("  2. Read the input.json next to it")
    print("  3. Write output.json next to it")
    print("Then re-run: lnx refresh --phase={next}\n")
    for p in prompts[:5]:
        print(f"  - {p}")
    if len(prompts) > 5:
        print(f"  ... and {len(prompts) - 5} more under {prompts[0].parent.parent}")


# ── Phases ───────────────────────────────────────────────────────

def phase1_extract(
    client: LinkedInClient,
    *,
    output: Path,
    since_ms: int | None,
    skip_network: bool = False,
) -> None:
    _print_section("PHASE 1 — extract raw data")
    n = extract.fetch_invitations(client, output=output)
    print(f"  invitations: {n}")
    if not skip_network:
        n = extract.fetch_network(client, output=output, since_ms=since_ms)
        print(f"  network:     {n}")
    n = extract.fetch_conversations(
        client, output=output, category="INBOX", with_messages=True
    )
    print(f"  conversations (INBOX): {n}")
    n = extract.fetch_conversations(
        client, output=output, category="STARRED", with_messages=True
    )
    print(f"  conversations (STARRED): {n}")


def phase2_classify_opportunities(*, output: Path, batch_size: int) -> None:
    _print_section("PHASE 2 — classify opportunities (agent-driven)")
    convos_path = output / "conversations.json"
    if not convos_path.exists():
        print(f"  ERROR: {convos_path} missing — run phase 1 first")
        sys.exit(2)
    items = json.loads(convos_path.read_text())
    prompts = batch_mod.write_batches(
        items=items,
        phase=2,
        template="classify_opportunities",
        output=output,
        batch_size=batch_size,
    )
    _print_agent_marker(2, prompts)


def phase3_classify_contacts(*, output: Path, batch_size: int, profile_cache: Path | None) -> None:
    _print_section("PHASE 3 — classify useful contacts (agent-driven)")
    cache_path = profile_cache or (output / "profile_cache.json")
    if not cache_path.exists():
        print(
            f"  WARN: profile cache not found at {cache_path}.\n"
            f"  Run the browser cacher first (lnx browser cache_profiles)\n"
            f"  to populate it from your network."
        )
        return
    cache = json.loads(cache_path.read_text())
    items = list(cache.values()) if isinstance(cache, dict) else cache
    prompts = batch_mod.write_batches(
        items=items,
        phase=3,
        template="classify_connections",
        output=output,
        batch_size=batch_size,
    )
    _print_agent_marker(3, prompts)


def phase4_research_companies(*, output: Path, batch_size: int) -> None:
    _print_section("PHASE 4 — research companies (agent-driven)")
    opps_path = output / "phase2_merged.json"
    contacts_path = output / "phase3_merged.json"
    if not opps_path.exists():
        print(f"  ERROR: {opps_path} missing — run phase 2 + merge first")
        sys.exit(2)
    opps = json.loads(opps_path.read_text())
    contacts = json.loads(contacts_path.read_text()) if contacts_path.exists() else []

    seen: set[str] = set()
    items: list[dict] = []
    for opp in opps:
        canon = score.canonical_name((opp.get("opportunity") or {}).get("company") or "")
        if not canon or canon.lower() in seen:
            continue
        seen.add(canon.lower())
        items.append({
            "company": canon,
            "pitched_role": (opp.get("opportunity") or {}).get("role_title"),
            "pitched_comp": _comp_summary(opp),
            "internal_contacts": [],
        })
    # Add notable companies from contacts
    for ct in contacts:
        canon = score.canonical_name(ct.get("current_company") or "")
        if canon and canon.lower() not in seen and (ct.get("current_company_tier") or 0) >= 3:
            seen.add(canon.lower())
            items.append({
                "company": canon,
                "pitched_role": None,
                "pitched_comp": None,
                "internal_contacts": [ct.get("publicId")],
            })

    prompts = batch_mod.write_batches(
        items=items, phase=4, template="research_companies",
        output=output, batch_size=batch_size,
    )
    _print_agent_marker(4, prompts)


def _comp_summary(opp: dict) -> str | None:
    o = opp.get("opportunity") or {}
    lo = o.get("comp_base_min_usd")
    hi = o.get("comp_base_max_usd")
    if not lo and not hi:
        return None
    if lo == hi or hi is None:
        return f"${int(lo or 0) // 1000}k"
    if lo is None:
        return f"≤ ${int(hi) // 1000}k"
    return f"${int(lo) // 1000}-{int(hi) // 1000}k"


def phase5_score_and_report(*, output: Path) -> None:
    _print_section("PHASE 5 — score + report")
    opps_path = output / "phase2_merged.json"
    companies_path = output / "phase4_merged.json"
    contacts_path = output / "phase3_merged.json"

    if not opps_path.exists():
        print(f"  ERROR: {opps_path} missing — run phase 2 + merge first")
        sys.exit(2)

    opps = json.loads(opps_path.read_text())
    companies = json.loads(companies_path.read_text()) if companies_path.exists() else []
    contacts = json.loads(contacts_path.read_text()) if contacts_path.exists() else []

    # Apply tier overrides + dedupe opportunities
    overrides = None  # use defaults from config
    for r in opps:
        score.apply_prestige_tier(r, tier_overrides=overrides)
    for c in companies:
        score.apply_prestige_tier(c, tier_overrides=overrides)
    opps = score.dedupe_opportunities(opps)

    paths = report.write_all(
        opportunities=opps, companies=companies, contacts=contacts, output=output
    )
    print("  Reports written:")
    for name, path in paths.items():
        print(f"    {name}: {path}")


# ── CLI ──────────────────────────────────────────────────────────

def _parse_phases(spec: str | None) -> set[int]:
    if not spec or spec == "all":
        return {1, 2, 3, 4, 5}
    parts = [p.strip() for p in spec.split(",") if p.strip()]
    return {int(p) for p in parts}


def _parse_since(spec: str | None) -> int | None:
    if not spec:
        return None
    try:
        d = datetime.strptime(spec, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return int(d.timestamp() * 1000)
    except ValueError as e:
        print(f"  ERROR: --since must be YYYY-MM-DD ({e})")
        sys.exit(2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lnx refresh", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--phase", help="comma-separated phases (e.g. 1,2,5). default: all")
    parser.add_argument("--since", help="incremental cutoff YYYY-MM-DD (phase 1 network)")
    parser.add_argument("--output", default="./lnx-data", type=Path)
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--profile-cache", type=Path, default=None,
                        help="path to profile_cache.json (defaults to {output}/profile_cache.json)")
    parser.add_argument("--no-enrich", action="store_true",
                        help="skip phase 4 (company research)")
    parser.add_argument("--skip-network", action="store_true",
                        help="skip the network fetch in phase 1")
    args = parser.parse_args(argv)

    args.output.mkdir(parents=True, exist_ok=True)
    phases = _parse_phases(args.phase)
    if args.no_enrich:
        phases.discard(4)
    since_ms = _parse_since(args.since)

    if 1 in phases:
        client = LinkedInClient.from_env()
        phase1_extract(client, output=args.output, since_ms=since_ms,
                       skip_network=args.skip_network)
    if 2 in phases:
        phase2_classify_opportunities(output=args.output, batch_size=args.batch_size)
        # If phase 2 outputs already populated, also auto-merge
        try:
            merged_path, n = merge.merge_phase(phase=2, output=args.output)
            print(f"  phase 2 merged: {n} records -> {merged_path}")
        except FileNotFoundError:
            pass
    if 3 in phases:
        phase3_classify_contacts(output=args.output, batch_size=args.batch_size,
                                 profile_cache=args.profile_cache)
        try:
            merged_path, n = merge.merge_phase(phase=3, output=args.output)
            print(f"  phase 3 merged: {n} records -> {merged_path}")
        except FileNotFoundError:
            pass
    if 4 in phases:
        phase4_research_companies(output=args.output, batch_size=args.batch_size)
        try:
            merged_path, n = merge.merge_phase(phase=4, output=args.output)
            print(f"  phase 4 merged: {n} records -> {merged_path}")
        except FileNotFoundError:
            pass
    if 5 in phases:
        phase5_score_and_report(output=args.output)

    return 0


if __name__ == "__main__":
    sys.exit(main())
