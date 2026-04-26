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


# ── refresh (placeholder) ────────────────────────────────────────

def cmd_refresh(args):
    print(
        "lnx refresh is a placeholder pending the pipeline modules. "
        "For now, drive phases manually:\n"
        "  1. lnx fetch invitations --output invitations.json\n"
        "  2. lnx fetch network --output network.json\n"
        "  3. lnx fetch conversations --with-messages --output convos.json\n"
        "  4. (run sub-agent classification)\n"
        "  5. lnx pipeline score && lnx pipeline report\n",
        file=sys.stderr,
    )
    return 1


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
    r = sub.add_parser("refresh", help="run the full pipeline (placeholder)")
    r.add_argument("--phase", help="comma-separated phases to run, e.g. 1,2,3")
    r.add_argument("--since", help="incremental cutoff (YYYY-MM-DD)")
    r.add_argument("--output", default=".", help="output directory")
    r.add_argument("--no-enrich", action="store_true", help="skip Phase 4 web research")
    r.set_defaults(func=cmd_refresh)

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
