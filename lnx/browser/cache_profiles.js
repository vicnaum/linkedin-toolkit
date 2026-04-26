// LinkedIn profile cache — long-running browser-side fetcher.
//
// Usage:
//   1. In a logged-in linkedin.com tab: ensure window.fetchLinkedInProfile is loaded
//      (paste fetch_profile.js first if not).
//   2. window.__fetcher_input = { publicIds: [...], cooldownDays: 14, baseDelayMs: 3000, jitterMs: 1500 };
//   3. window.__profile_cache_disk = {...}  // existing cache from disk
//   4. await window.startProfileFetcher();
//
// Inspect: window.__fetcher_state
// Abort: window.__fetcher_abort = true;  (graceful — completes current fetch then exits)
//
// Auto-flushes: every 20 fetches it triggers a Blob download of merged cache to
// ~/Downloads/profile_cache.json (filename includes timestamp + done count).
// Plus a final fetcher_state.json on exit.

(function () {
  if (typeof window.fetchLinkedInProfile !== 'function') {
    throw new Error('fetchLinkedInProfile() helper not loaded. Paste fetch_profile.js first.');
  }

  function nowIso() { return new Date().toISOString(); }
  function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

  function downloadJson(filename, obj) {
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function isCacheFresh(entry, cooldownDays) {
    if (!entry || !entry.fetched_at) return false;
    try {
      const fa = new Date(entry.fetched_at);
      const ageMs = Date.now() - fa.getTime();
      return ageMs < cooldownDays * 24 * 60 * 60 * 1000;
    } catch { return false; }
  }

  window.startProfileFetcher = async function startProfileFetcher() {
    const input = window.__fetcher_input;
    if (!input || !Array.isArray(input.publicIds)) {
      throw new Error('window.__fetcher_input.publicIds required');
    }
    const ids = input.publicIds.slice();
    const cooldownDays = input.cooldownDays || 14;
    const baseDelayMs = input.baseDelayMs || 3000;
    const jitterMs = input.jitterMs || 1500;
    const slowFetchMs = input.slowFetchMs || 10000;
    const flushEvery = input.flushEvery || 20;

    // Seed merged cache from disk-state passed in by caller
    const cache = Object.assign({}, window.__profile_cache_disk || {});
    const initialKeys = new Set(Object.keys(cache));

    window.__fetcher_state = {
      started_at: nowIso(),
      total: ids.length,
      done: 0,
      fetched: 0,
      cache_hits: 0,
      errors: [],
      halted: false,
      halt_reason: null,
      current: null,
      current_started_at: null,
      last_flush_at: null,
      flushes_done: 0,
    };
    const state = window.__fetcher_state;
    window.__fetcher_abort = false;
    window.__fetcher_cache = cache;       // accessible for inspection

    function flush(label) {
      const ts = nowIso().replace(/[:.]/g, '-');
      downloadJson(`profile_cache.${state.done}.${ts}.${label}.json`, cache);
      state.last_flush_at = nowIso();
      state.flushes_done++;
    }

    function halt(reason) {
      state.halted = true;
      state.halt_reason = reason;
      const ts = nowIso().replace(/[:.]/g, '-');
      flush('halt');
      downloadJson(`fetcher_state.${ts}.halt.json`, state);
    }

    let consecutiveSlow = 0;

    for (const pid of ids) {
      if (window.__fetcher_abort) {
        halt('user_abort');
        return state;
      }

      // Cache check (within TTL)
      if (isCacheFresh(cache[pid], cooldownDays)) {
        state.cache_hits++;
        state.done++;
        continue;
      }

      state.current = pid;
      state.current_started_at = nowIso();
      const t0 = Date.now();
      let prof = null;
      let errMsg = null;
      let httpStatus = null;
      try {
        // delayMs:0 — we manage pacing ourselves outside
        prof = await window.fetchLinkedInProfile(pid, { delayMs: 0 });
      } catch (e) {
        errMsg = String(e && e.message || e);
        // Heuristic status detection — fetch_profile.js may throw with status info
        const m = /(\d{3})/.exec(errMsg);
        if (m) httpStatus = parseInt(m[1], 10);
      }
      const elapsed = Date.now() - t0;

      if (httpStatus === 429) {
        state.errors.push({ pid, status: 429, msg: errMsg, at: nowIso() });
        halt('http_429');
        return state;
      }
      if (httpStatus === 401 || httpStatus === 403) {
        state.errors.push({ pid, status: httpStatus, msg: errMsg, at: nowIso() });
        halt('auth_failure');
        return state;
      }
      if (httpStatus && httpStatus >= 500) {
        // 5xx: 30s backoff and retry once
        state.errors.push({ pid, status: httpStatus, msg: errMsg, at: nowIso(), retried: true });
        await sleep(30000);
        try {
          prof = await window.fetchLinkedInProfile(pid, { delayMs: 0 });
          errMsg = null; httpStatus = null;
        } catch (e2) {
          errMsg = String(e2 && e2.message || e2);
          const m2 = /(\d{3})/.exec(errMsg);
          httpStatus = m2 ? parseInt(m2[1], 10) : null;
          state.errors.push({ pid, status: httpStatus, msg: errMsg, at: nowIso(), final: true });
        }
      }

      if (prof) {
        prof.fetched_at = nowIso();
        prof.fetched_by_phase = 'cache_profiles_js';
        prof._flags = prof._flags || [];
        prof._observation_notes = prof._observation_notes || '';
        cache[pid] = prof;
        state.fetched++;
      } else if (errMsg) {
        // Non-blocking error already recorded; mark this pid with an error stub
        cache[pid] = {
          fetched_at: nowIso(),
          fetched_by_phase: 'cache_profiles_js',
          fetch_error: errMsg,
          fetch_status: httpStatus,
          _flags: ['fetch_error'],
        };
      }

      state.done++;
      state.current = null;

      // Slow-fetch detector
      if (elapsed > slowFetchMs) {
        consecutiveSlow++;
        state.errors.push({ pid, slow_ms: elapsed, at: nowIso() });
        if (consecutiveSlow >= 2) {
          // Two slow in a row → 5 min pause
          state.errors.push({ pause: '5min', after_consecutive_slow: consecutiveSlow, at: nowIso() });
          flush('slow-pause');
          await sleep(5 * 60 * 1000);
          consecutiveSlow = 0;
        }
      } else {
        consecutiveSlow = 0;
      }

      // Periodic flush
      if (state.fetched > 0 && state.fetched % flushEvery === 0 && state.done > 0) {
        flush('periodic');
      }

      // Pacing
      const jitter = Math.floor(Math.random() * jitterMs);
      await sleep(baseDelayMs + jitter);
    }

    // Done
    flush('final');
    const ts = nowIso().replace(/[:.]/g, '-');
    downloadJson(`fetcher_state.${ts}.final.json`, state);
    state.halted = false;
    state.halt_reason = null;
    return state;
  };

  console.log('Profile fetcher loaded. Set window.__fetcher_input and call startProfileFetcher().');
})();
