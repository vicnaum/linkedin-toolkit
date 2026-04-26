/**
 * LinkedIn profile fetcher (browser-side helper).
 *
 * Self-contained async function. Paste into a logged-in linkedin.com tab via
 * `mcp__claude-in-chrome__javascript_tool` (or the DevTools console) and call:
 *
 *   await fetchLinkedInProfile('noah-farrar-8132073a0')
 *
 * Returns the same normalized dict as the Python `LinkedInClient.fetch_profile`.
 *
 * Auth: relies on the session cookies of the active tab (`credentials:'include'`).
 * `csrf-token` is read from JSESSIONID. No extra setup needed.
 *
 * Endpoint:
 *   GET /voyager/api/identity/dash/profiles
 *       ?q=memberIdentity
 *       &memberIdentity=<public_id_OR_urn>
 *       &decorationId=com.linkedin.voyager.dash.deco.identity.profile.FullProfileWithEntities-101
 *
 * `memberIdentity` accepts either the `publicIdentifier` (e.g. "noah-farrar-8132073a0")
 * or the bare profile id (e.g. "ACoAAGJGS88B...") — NOT a full urn:li:fsd_profile:... string.
 */

async function fetchLinkedInProfile(publicIdOrUrn, opts = {}) {
  const delayMs = opts.delayMs == null ? 600 : opts.delayMs;

  // Accept full URNs and strip prefix.
  let memberIdentity = publicIdOrUrn;
  const urnMatch = /^urn:li:fsd_profile:(.+)$/.exec(memberIdentity);
  if (urnMatch) memberIdentity = urnMatch[1];

  const csrfMatch = document.cookie.match(/JSESSIONID="?([^";]+)"?/);
  if (!csrfMatch) throw new Error('JSESSIONID cookie not found — not logged in?');
  const csrf = csrfMatch[1];

  const url =
    '/voyager/api/identity/dash/profiles' +
    '?q=memberIdentity' +
    '&memberIdentity=' + encodeURIComponent(memberIdentity) +
    '&decorationId=com.linkedin.voyager.dash.deco.identity.profile.FullProfileWithEntities-101';

  const r = await fetch(url, {
    credentials: 'include',
    headers: {
      'csrf-token': csrf,
      'x-restli-protocol-version': '2.0.0',
      'accept': 'application/vnd.linkedin.normalized+json+2.1',
    },
  });
  if (r.status === 429) throw new Error('Rate limited (429) — back off and retry');
  if (!r.ok) throw new Error('HTTP ' + r.status + ' fetching profile ' + memberIdentity);
  const json = await r.json();

  const result = normalizeProfile(json);

  if (delayMs > 0) await new Promise(res => setTimeout(res, delayMs));
  return result;
}

function _fmtAttributedText(v) {
  if (v == null || typeof v !== 'object') return v;
  if (Array.isArray(v)) return v.map(_fmtAttributedText);
  // AttributedText: { _type, attributes:[], text:"..." }
  if ('text' in v && typeof v.text === 'string' && 'attributes' in v) return v.text;
  const out = {};
  for (const [k, vv] of Object.entries(v)) {
    if (k.startsWith('$') || k === '$anti_abuse_metadata' || k === 'attributes') continue;
    if (k.startsWith('multiLocale')) continue; // duplicates of locale-specific fields
    out[k] = _fmtAttributedText(vv);
  }
  return out;
}

function _dateLabel(d) {
  if (!d) return null;
  if (d.year && d.month) return `${d.year}-${String(d.month).padStart(2, '0')}`;
  if (d.year) return String(d.year);
  return null;
}

function normalizeProfile(json) {
  const inc = (json && json.included) || [];
  const byUrn = {};
  for (const x of inc) if (x && x.entityUrn) byUrn[x.entityUrn] = x;

  // The request can include multiple Profile records (creators/colleagues, etc).
  // The TARGET profile is the URN listed in `data.*elements[0]`.
  const data = json && json.data;
  const targetUrn = data && data['*elements'] && data['*elements'][0];
  let profile = targetUrn ? byUrn[targetUrn] : null;
  if (!profile || profile.$type !== 'com.linkedin.voyager.dash.identity.profile.Profile') {
    profile = inc.find(x => x.$type === 'com.linkedin.voyager.dash.identity.profile.Profile');
  }
  if (!profile) {
    return {
      publicId: null, firstName: null, lastName: null, headline: null,
      location: null, currentCompany: null, currentTitle: null, summary: null, experience: [],
    };
  }

  // Location: locationName / address / geo lookup
  let location = profile.locationName || null;
  if (!location && profile.address) {
    const addr = _fmtAttributedText(profile.address);
    location = typeof addr === 'string' ? addr : null;
  }
  if (!location && profile.geoLocation && profile.geoLocation.geoUrn) {
    const geo = byUrn[profile.geoLocation.geoUrn];
    if (geo) location = geo.defaultLocalizedName || geo.defaultLocalizedNameWithoutCountryName || null;
  }

  // Positions: walk the URN graph (don't filter all Position records globally — the
  // response can include positions belonging to OTHER profiles cited in this one's
  // experience descriptions etc.).
  // Profile.*profilePositionGroups -> CollectionResponse.*elements ->
  //   PositionGroup.*profilePositionInPositionGroup -> CollectionResponse.*elements -> Position
  const positions = [];
  const pgColl = profile['*profilePositionGroups'] && byUrn[profile['*profilePositionGroups']];
  const pgUrns = (pgColl && pgColl['*elements']) || [];
  for (const pgUrn of pgUrns) {
    const pg = byUrn[pgUrn];
    if (!pg) continue;
    const innerColl = pg['*profilePositionInPositionGroup'] && byUrn[pg['*profilePositionInPositionGroup']];
    const posUrns = (innerColl && innerColl['*elements']) || [];
    for (const pUrn of posUrns) {
      const p = byUrn[pUrn];
      if (p && p.$type === 'com.linkedin.voyager.dash.identity.profile.Position') positions.push(p);
    }
  }
  positions.sort((a, b) => {
    const sa = (a.dateRange && a.dateRange.start) ? (a.dateRange.start.year || 0) * 12 + (a.dateRange.start.month || 0) : 0;
    const sb = (b.dateRange && b.dateRange.start) ? (b.dateRange.start.year || 0) * 12 + (b.dateRange.start.month || 0) : 0;
    return sb - sa;
  });

  const experience = positions.map(p => {
    const dr = p.dateRange || {};
    let company = _fmtAttributedText(p.companyName) || null;
    if (!company && p['*company']) {
      const co = byUrn[p['*company']];
      if (co) company = _fmtAttributedText(co.name) || null;
    }
    const start = dr.start ? _dateLabel(dr.start) : null;
    const end = dr.end ? _dateLabel(dr.end) : (start ? 'present' : null);
    return {
      company,
      title: _fmtAttributedText(p.title) || null,
      from: start,
      to: end,
      location: _fmtAttributedText(p.locationName) || _fmtAttributedText(p.geoLocationName) || null,
      description: _fmtAttributedText(p.description) || null,
    };
  });

  const current = experience.find(e => e.to === 'present') || experience[0] || {};

  return {
    publicId: profile.publicIdentifier || null,
    firstName: _fmtAttributedText(profile.firstName) || null,
    lastName: _fmtAttributedText(profile.lastName) || null,
    headline: _fmtAttributedText(profile.headline) || null,
    location: location || null,
    currentCompany: current.company || null,
    currentTitle: current.title || null,
    summary: _fmtAttributedText(profile.summary) || null,
    experience,
  };
}

// Make available in the tab if pasted directly.
if (typeof window !== 'undefined') {
  window.fetchLinkedInProfile = fetchLinkedInProfile;
  window.normalizeLinkedInProfile = normalizeProfile;
}
