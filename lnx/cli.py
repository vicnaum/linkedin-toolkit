"""lnx — LinkedIn Toolkit CLI.

Subcommands:
    auth              status | set | clear | test
    fetch             me | invitations | network | conversations | starred |
                      unread | messages | profile
    star <urn>        star a conversation
    unstar <urn>      unstar
    send <urn> <text> send a message
    browser <name>    print a browser snippet to stdout
    refresh           run the full pipeline (placeholder until pipeline ships)
    version
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from lnx import __version__


def _client():
    """Build a LinkedInClient from env / credentials file."""
    from lnx.api import LinkedInClient
    return LinkedInClient.from_env()


def _print_json(obj) -> None:
    json.dump(obj, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")


def _confirm(prompt: str, *, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    try:
        ans = input(f"{prompt} [y/N] ").strip().lower()
    except EOFError:
        return False
    return ans in ("y", "yes")


def _write_or_print(args, payload) -> None:
    if getattr(args, "output", None):
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(json.dumps(payload, indent=2, ensure_ascii=False))
        print(f"wrote {args.output} ({len(payload) if hasattr(payload, '__len__') else 'object'})")
    else:
        _print_json(payload)


# ── auth ─────────────────────────────────────────────────────────

def cmd_auth_status(args):
    from lnx import auth
    s = auth.status()
    _print_json(s)
    return 0 if s["li_at"] == "set" and s["jsessionid"] == "set" else 1


def cmd_auth_set(args):
    from lnx import auth
    auth.save(li_at=args.li_at, jsessionid=args.jsessionid, mailbox_urn=args.mailbox_urn, source=args.source)
    print(f"saved credentials to {auth.CREDS_PATH}")
    return 0


def cmd_auth_clear(args):
    from lnx import auth
    if auth.clear():
        print(f"removed {auth.CREDS_PATH}")
    else:
        print("no credentials file to remove")
    return 0


def cmd_auth_test(args):
    from lnx import auth
    ok, msg = auth.test()
    print(("OK: " if ok else "FAIL: ") + msg)
    return 0 if ok else 1


# ── fetch ────────────────────────────────────────────────────────

def cmd_fetch_me(args):
    data = _client().fetch_me()
    _write_or_print(args, data or {})
    return 0


def cmd_fetch_invitations(args):
    c = _client()
    raw = c.fetch_invitations()
    payload = c.clean_invitations(raw) if args.clean else raw
    _write_or_print(args, payload)
    return 0


def cmd_fetch_network(args):
    c = _client()
    items = c.fetch_network(since_ms=args.since_ms)
    _write_or_print(args, items)
    return 0


def cmd_fetch_conversations(args):
    c = _client()
    raw = c.fetch_conversations_by_category(args.category, max_results=args.max)
    if args.with_messages:
        raw = c.fetch_messages_for_conversations(raw)
    payload = [c.clean_conversation(x) for x in raw] if args.clean else raw
    _write_or_print(args, payload)
    return 0


def cmd_fetch_unread(args):
    c = _client()
    raw = c.fetch_unread(max_results=args.max)
    if args.with_messages:
        raw = c.fetch_messages_for_conversations(raw)
    payload = [c.clean_conversation(x) for x in raw] if args.clean else raw
    _write_or_print(args, payload)
    return 0


def cmd_fetch_messages(args):
    c = _client()
    raw = c.fetch_messages_for_conversations([{"entityUrn": args.urn}])
    payload = [c.clean_conversation(x) for x in raw] if args.clean else raw
    _write_or_print(args, payload[0] if payload else {})
    return 0


def cmd_fetch_profile(args):
    prof = _client().fetch_profile(args.public_id)
    _write_or_print(args, prof)
    return 0


# ── write actions ────────────────────────────────────────────────

def cmd_star(args):
    if not _confirm(f"Star conversation {args.urn}?", assume_yes=args.yes):
        print("aborted")
        return 1
    status = _client().add_category([args.urn], "STARRED")
    print(f"HTTP {status}")
    return 0 if status in (200, 204) else 2


def cmd_unstar(args):
    if not _confirm(f"Unstar conversation {args.urn}?", assume_yes=args.yes):
        print("aborted")
        return 1
    status = _client().remove_category([args.urn], "STARRED")
    print(f"HTTP {status}")
    return 0 if status in (200, 204) else 2


def cmd_send(args):
    print(f"To:   {args.urn}")
    print(f"Text: {args.text}")
    if not _confirm("Send this message?", assume_yes=args.yes):
        print("aborted")
        return 1
    status = _client().send_message(args.urn, args.text)
    print(f"HTTP {status}")
    return 0 if status in (200, 201) else 2


# ── browser ──────────────────────────────────────────────────────

def cmd_browser(args):
    from lnx import browser
    if args.list:
        print("\n".join(browser.list_snippets()))
        return 0
    if not args.snippet:
        print("usage: lnx browser <snippet> | --list", file=sys.stderr)
        return 2
    sys.stdout.write(browser.snippet(args.snippet))
    sys.stdout.write("\n")
    return 0


# ── refresh ──────────────────────────────────────────────────────

def cmd_refresh(args):
    from lnx import refresh
    argv = []
    if args.phase:
        argv += ["--phase", args.phase]
    if args.since:
        argv += ["--since", args.since]
    if args.output:
        argv += ["--output", args.output]
    if args.no_enrich:
        argv += ["--no-enrich"]
    if args.batch_size:
        argv += ["--batch-size", str(args.batch_size)]
    if args.profile_cache:
        argv += ["--profile-cache", args.profile_cache]
    if args.skip_network:
        argv += ["--skip-network"]
    return refresh.main(argv)


# ── pipeline subcommands ────────────────────────────────────────

def cmd_pipeline_merge(args):
    from lnx.pipeline import merge
    from pathlib import Path
    merged_path, n = merge.merge_phase(phase=args.phase, output=Path(args.output))
    print(f"merged {n} records -> {merged_path}")
    return 0


def cmd_pipeline_score(args):
    from lnx import refresh
    from pathlib import Path
    refresh.phase5_score_and_report(output=Path(args.output))
    return 0


def cmd_pipeline_report(args):
    """Re-run report generation from existing merged datasets."""
    from lnx.pipeline import report
    from pathlib import Path
    out = Path(args.output)
    opps = json.loads((out / "phase2_merged.json").read_text()) if (out / "phase2_merged.json").exists() else []
    companies = json.loads((out / "phase4_merged.json").read_text()) if (out / "phase4_merged.json").exists() else []
    contacts = json.loads((out / "phase3_merged.json").read_text()) if (out / "phase3_merged.json").exists() else []
    paths = report.write_all(opportunities=opps, companies=companies, contacts=contacts, output=out)
    for k, v in paths.items():
        print(f"  {k}: {v}")
    return 0


def cmd_pipeline_batch(args):
    """Re-prepare per-batch prompts for a given phase from merged inputs."""
    from lnx.pipeline import batch as batch_mod
    from pathlib import Path
    out = Path(args.output)
    if args.phase == 2:
        items = json.loads((out / "conversations.json").read_text())
        template = "classify_opportunities"
    elif args.phase == 3:
        cache_path = Path(args.profile_cache) if args.profile_cache else (out / "profile_cache.json")
        items = json.loads(cache_path.read_text())
        if isinstance(items, dict):
            items = list(items.values())
        template = "classify_connections"
    elif args.phase == 4:
        items = json.loads((out / "phase2_merged.json").read_text())
        template = "research_companies"
    else:
        print(f"phase {args.phase} not batchable", file=sys.stderr)
        return 2
    prompts = batch_mod.write_batches(
        items=items, phase=args.phase, template=template,
        output=out, batch_size=args.batch_size,
    )
    print(f"wrote {len(prompts)} prompts under {out}/phase{args.phase}/")
    return 0


# ── version ──────────────────────────────────────────────────────

def cmd_version(args):
    print(f"lnx {__version__}")
    return 0


# ── parser ───────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="lnx",
        description="LinkedIn Toolkit — Voyager API client + pipeline + skill",
    )
    p.add_argument("--version", "-V", action="version", version=f"lnx {__version__}")
    p.set_defaults(func=lambda _a: (p.print_help() or 0))
    sub = p.add_subparsers(dest="cmd")

    # auth
    a = sub.add_parser("auth", help="manage credentials at ~/.config/lnx/credentials.json")
    a_sub = a.add_subparsers(dest="auth_cmd", required=True)

    sa = a_sub.add_parser("status", help="show credential presence (no secret values)")
    sa.set_defaults(func=cmd_auth_status)

    se = a_sub.add_parser("set", help="store credentials")
    se.add_argument("--li-at", required=True)
    se.add_argument("--jsessionid", required=True)
    se.add_argument("--mailbox-urn", default=None)
    se.add_argument("--source", default="manual")
    se.set_defaults(func=cmd_auth_set)

    cl = a_sub.add_parser("clear", help="remove the credentials file")
    cl.set_defaults(func=cmd_auth_clear)

    te = a_sub.add_parser("test", help="verify credentials by hitting /voyager/api/me")
    te.set_defaults(func=cmd_auth_test)

    # fetch
    f = sub.add_parser("fetch", help="fetch data from LinkedIn")
    f_sub = f.add_subparsers(dest="fetch_cmd", required=True)

    fme = f_sub.add_parser("me", help="GET /voyager/api/me (raw normalized response)")
    fme.add_argument("--output", "-o")
    fme.set_defaults(func=cmd_fetch_me)

    fi = f_sub.add_parser("invitations", help="received connection invitations")
    fi.add_argument("--output", "-o")
    fi.add_argument("--clean", action="store_true", help="emit trimmed objects (default: raw)")
    fi.set_defaults(func=cmd_fetch_invitations)

    fn = f_sub.add_parser("network", help="1st-degree connections, sorted RECENTLY_ADDED")
    fn.add_argument("--output", "-o")
    fn.add_argument("--since-ms", type=int, default=None,
                    help="stop pagination at this connectedAt epoch ms (incremental)")
    fn.set_defaults(func=cmd_fetch_network)

    fc = f_sub.add_parser("conversations", help="paginate inbox / starred / etc.")
    fc.add_argument("--output", "-o")
    fc.add_argument("--category", default="INBOX",
                    choices=["INBOX", "STARRED", "ARCHIVE", "INMAIL", "SPAM", "MESSAGE_REQUEST_PENDING",
                             "PRIMARY_INBOX", "SECONDARY_INBOX"])
    fc.add_argument("--max", type=int, default=None, help="cap results")
    fc.add_argument("--with-messages", action="store_true",
                    help="also fetch full message thread for each conversation")
    fc.add_argument("--clean", action="store_true", help="emit trimmed objects")
    fc.set_defaults(func=cmd_fetch_conversations)

    fu = f_sub.add_parser("unread", help="conversations with read=False or unreadCount>0 (filtered client-side; § Q-NO-UNREAD-CATEGORY)")
    fu.add_argument("--output", "-o")
    fu.add_argument("--max", type=int, default=1000)
    fu.add_argument("--with-messages", action="store_true")
    fu.add_argument("--clean", action="store_true")
    fu.set_defaults(func=cmd_fetch_unread)

    fm = f_sub.add_parser("messages", help="full thread for a single conversation URN")
    fm.add_argument("urn", help="conversation URN, e.g. urn:li:msg_conversation:(2-...)")
    fm.add_argument("--output", "-o")
    fm.add_argument("--clean", action="store_true")
    fm.set_defaults(func=cmd_fetch_messages)

    fp = f_sub.add_parser("profile", help="member profile by public ID or bare URN")
    fp.add_argument("public_id")
    fp.add_argument("--output", "-o")
    fp.set_defaults(func=cmd_fetch_profile)

    # write actions
    s = sub.add_parser("star", help="star a conversation")
    s.add_argument("urn")
    s.add_argument("--yes", "-y", action="store_true")
    s.set_defaults(func=cmd_star)

    u = sub.add_parser("unstar", help="unstar a conversation")
    u.add_argument("urn")
    u.add_argument("--yes", "-y", action="store_true")
    u.set_defaults(func=cmd_unstar)

    snd = sub.add_parser("send", help="send a plain-text message to an existing conversation")
    snd.add_argument("urn")
    snd.add_argument("text")
    snd.add_argument("--yes", "-y", action="store_true")
    snd.set_defaults(func=cmd_send)

    # browser
    b = sub.add_parser("browser", help="print a browser snippet to stdout for paste-into-DevTools")
    b.add_argument("snippet", nargs="?", help="snippet name (e.g. fetch_profile, cache_profiles)")
    b.add_argument("--list", action="store_true", help="list available snippets")
    b.set_defaults(func=cmd_browser)

    # refresh
    r = sub.add_parser("refresh", help="run the full pipeline (extract → classify → research → score → report)")
    r.add_argument("--phase", help="comma-separated phases to run, e.g. 1,2,3")
    r.add_argument("--since", help="incremental cutoff (YYYY-MM-DD)")
    r.add_argument("--output", default="./lnx-data", help="output directory")
    r.add_argument("--batch-size", type=int, default=50)
    r.add_argument("--profile-cache", default=None, help="path to profile_cache.json")
    r.add_argument("--no-enrich", action="store_true", help="skip Phase 4 web research")
    r.add_argument("--skip-network", action="store_true", help="skip network fetch in Phase 1")
    r.set_defaults(func=cmd_refresh)

    # pipeline (granular operations)
    pi = sub.add_parser("pipeline", help="granular pipeline operations (merge, score, report, batch)")
    pi_sub = pi.add_subparsers(dest="pipeline_cmd", required=True)

    pim = pi_sub.add_parser("merge", help="merge per-batch agent outputs into phaseN_merged.json")
    pim.add_argument("phase", type=int)
    pim.add_argument("--output", default="./lnx-data")
    pim.set_defaults(func=cmd_pipeline_merge)

    pis = pi_sub.add_parser("score", help="run phase 5 (score + report) from merged datasets")
    pis.add_argument("--output", default="./lnx-data")
    pis.set_defaults(func=cmd_pipeline_score)

    pir = pi_sub.add_parser("report", help="re-generate Markdown reports from merged datasets")
    pir.add_argument("--output", default="./lnx-data")
    pir.set_defaults(func=cmd_pipeline_report)

    pib = pi_sub.add_parser("batch", help="prepare per-batch prompts for a phase")
    pib.add_argument("phase", type=int, choices=[2, 3, 4])
    pib.add_argument("--output", default="./lnx-data")
    pib.add_argument("--batch-size", type=int, default=50)
    pib.add_argument("--profile-cache", default=None)
    pib.set_defaults(func=cmd_pipeline_batch)

    # version
    v = sub.add_parser("version", help="print version")
    v.set_defaults(func=cmd_version)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
