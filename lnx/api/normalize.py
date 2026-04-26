"""Resolve LinkedIn's normalized JSON shape (data + included).

LinkedIn's "normalized" responses store URN refs in `data` (and
`data.*elements`) and the actual records in a flat `included[]` array.
See § Q-NORMALIZED-RESOLVE in references/endpoints.md.

This module provides:
    build_index(included)  -> {entityUrn: record}
    resolve(index, urn)    -> record or None
    target_profile(json)   -> the Profile record matched by data.*elements[0]
    walk_positions(json)   -> [Position] in the requested profile's order
"""

from __future__ import annotations

from lnx.api.encoding import fmt, date_label

PROFILE_TYPE = "com.linkedin.voyager.dash.identity.profile.Profile"
POSITION_TYPE = "com.linkedin.voyager.dash.identity.profile.Position"


def build_index(included: list[dict]) -> dict[str, dict]:
    """Map entityUrn -> record for every record in `included[]`."""
    return {x.get("entityUrn"): x for x in (included or []) if x.get("entityUrn")}


def resolve(index: dict[str, dict], urn: str | None) -> dict | None:
    if not urn:
        return None
    return index.get(urn)


def target_profile(json_doc: dict) -> dict | None:
    """Return the Profile record matched by `data.*elements[0]`.

    See § Q-MULTIPLE-PROFILES — `included[]` may contain extra Profile records
    cited from PositionGroups; never use a global `find($type==Profile)`.
    Falls back to the first `Profile` if `*elements[0]` resolution fails (e.g.
    when LinkedIn returns a stripped response shape).
    """
    if not json_doc:
        return None
    included = json_doc.get("included") or []
    index = build_index(included)
    elements = (json_doc.get("data") or {}).get("*elements") or []
    if elements:
        target = index.get(elements[0])
        if target and target.get("$type") == PROFILE_TYPE:
            return target
    for x in included:
        if x.get("$type") == PROFILE_TYPE:
            return x
    return None


def walk_positions(json_doc: dict) -> list[dict]:
    """Walk Profile.*profilePositionGroups -> PositionGroup -> Position.

    See § Q-POSITION-GRAPH-WALK. Globally filtering `included[]` by
    `$type == Position` mixes in stale rows from other Profiles.
    """
    profile = target_profile(json_doc)
    if not profile:
        return []
    index = build_index(json_doc.get("included") or [])

    out: list[dict] = []
    pg_coll = resolve(index, profile.get("*profilePositionGroups"))
    for pg_urn in (pg_coll or {}).get("*elements") or []:
        pg = resolve(index, pg_urn) or {}
        inner = resolve(index, pg.get("*profilePositionInPositionGroup"))
        for p_urn in (inner or {}).get("*elements") or []:
            p = resolve(index, p_urn)
            if p and p.get("$type") == POSITION_TYPE:
                out.append(p)
    return out


def empty_profile() -> dict:
    return {
        "publicId": None,
        "firstName": None,
        "lastName": None,
        "headline": None,
        "location": None,
        "currentCompany": None,
        "currentTitle": None,
        "summary": None,
        "experience": [],
    }


def normalize_profile(json_doc: dict) -> dict:
    """Convert a raw FullProfileWithEntities response into a flat normalized dict.

    Returns the toolkit's standard profile shape:
      {publicId, firstName, lastName, headline, location,
       currentCompany, currentTitle, summary, experience: [...]}

    Missing fields are None (or [] for experience).
    """
    profile = target_profile(json_doc)
    if not profile:
        return empty_profile()
    index = build_index((json_doc or {}).get("included") or [])

    # Location: locationName is usually null on modern profiles.
    location = profile.get("locationName")
    if not location:
        geo_loc = profile.get("geoLocation") or {}
        geo = resolve(index, geo_loc.get("geoUrn")) or {}
        location = (
            geo.get("defaultLocalizedName")
            or geo.get("defaultLocalizedNameWithoutCountryName")
        )

    positions = walk_positions(json_doc)

    def _start_key(p: dict) -> int:
        s = (p.get("dateRange") or {}).get("start") or {}
        return (s.get("year") or 0) * 12 + (s.get("month") or 0)

    positions.sort(key=_start_key, reverse=True)

    experience: list[dict] = []
    for p in positions:
        dr = p.get("dateRange") or {}
        company = fmt(p.get("companyName"))
        if not company and p.get("*company"):
            co = resolve(index, p.get("*company")) or {}
            company = fmt(co.get("name")) or None
        start = date_label(dr.get("start"))
        end = date_label(dr.get("end")) if dr.get("end") else ("present" if start else None)
        experience.append({
            "company": company or None,
            "title": fmt(p.get("title")) or None,
            "from": start,
            "to": end,
            "location": fmt(p.get("locationName")) or fmt(p.get("geoLocationName")) or None,
            "description": fmt(p.get("description")) or None,
        })

    current = next((e for e in experience if e["to"] == "present"), None)
    if current is None and experience:
        current = experience[0]
    current = current or {}

    return {
        "publicId": profile.get("publicIdentifier") or None,
        "firstName": fmt(profile.get("firstName")) or None,
        "lastName": fmt(profile.get("lastName")) or None,
        "headline": fmt(profile.get("headline")) or None,
        "location": location or None,
        "currentCompany": current.get("company") or None,
        "currentTitle": current.get("title") or None,
        "summary": fmt(profile.get("summary")) or None,
        "experience": experience,
    }


def normalize_connection_page(json_doc: dict) -> list[dict]:
    """Resolve a /relationships/dash/connections page into flat dicts.

    Each entry: {firstName, lastName, headline, publicIdentifier,
                 profileUrn, connectionUrn, connectedAt}.
    """
    if not json_doc:
        return []
    refs = (json_doc.get("data") or {}).get("*elements") or []
    index = build_index(json_doc.get("included") or [])
    out: list[dict] = []
    for cur in refs:
        conn = index.get(cur)
        if not conn:
            continue
        prof = resolve(index, conn.get("*connectedMemberResolutionResult")) or {}
        out.append({
            "firstName": fmt(prof.get("firstName", "")),
            "lastName": fmt(prof.get("lastName", "")),
            "headline": fmt(prof.get("headline", "")) or "",
            "publicIdentifier": prof.get("publicIdentifier", ""),
            "profileUrn": prof.get("entityUrn"),
            "connectionUrn": conn.get("entityUrn"),
            "connectedAt": conn.get("createdAt", 0),
        })
    return out


def clean_invitations(raw: list[dict]) -> list[dict]:
    """Trim raw invitationViews entries to the useful fields."""
    cleaned = []
    for el in raw:
        inv = el.get("invitation", {})
        member = inv.get("fromMember", {})
        mutuals = 0
        for insight in el.get("insights", []):
            shared = insight.get("sharedInsight", {})
            for key, val in shared.items():
                if "SharedConnections" in key:
                    mutuals = val.get("numSharedConnections", 0) or mutuals
        cleaned.append({
            "firstName": fmt(member.get("firstName", "")),
            "lastName": fmt(member.get("lastName", "")),
            "occupation": fmt(member.get("occupation", "")),
            "message": fmt(inv.get("message", "")),
            "mutualConnections": mutuals,
            "sentAt": inv.get("sentTime", 0),
        })
    return cleaned


def clean_conversation(c: dict) -> dict:
    """Trim a raw conversation to the useful fields with text unwrapped."""
    participants = []
    for p in c.get("conversationParticipants") or []:
        ptype = p.get("participantType") or {}
        if ptype.get("member"):
            m = ptype["member"]
            participants.append({
                "type": "member",
                "name": f"{fmt(m.get('firstName', '')) or ''} {fmt(m.get('lastName', '')) or ''}".strip(),
                "headline": fmt(m.get("headline")) or "",
                "profileUrl": m.get("profileUrl"),
                "publicIdentifier": m.get("publicIdentifier"),
                "hostUrn": p.get("hostIdentityUrn"),
            })
        elif ptype.get("organization"):
            participants.append({
                "type": "org",
                "name": fmt(ptype["organization"].get("name")),
                "hostUrn": p.get("hostIdentityUrn"),
            })
    return {
        "conversationUrn": c.get("entityUrn"),
        "lastActivityAt": c.get("lastActivityAt"),
        "lastReadAt": c.get("lastReadAt"),
        "unreadCount": c.get("unreadCount"),
        "read": c.get("read"),
        "categories": c.get("categories"),
        "title": fmt(c.get("title")),
        "shortHeadline": fmt(c.get("shortHeadlineText")),
        "participants": participants,
        "messages": c.get("messages") or [],
    }
