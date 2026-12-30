# Plan: Remove all constraints from trace panel document links

- Spec compliance: ✅ Approved with minor — combined reviewer (small change). No URL validation remains in runtime, editor, help text or code; behaviour otherwise unchanged. User decision 2026-12-30: "No checks at all" (javascript:/data: allowed; React 19 still blocks javascript: hrefs by itself).
- Code quality: ✅ Approved with minor (base SHA: 97b11f9, head SHA: f679941) — 4 findings, all fixed:
  - minor: a link whose URL became empty after filling placeholders rendered `href=""` (opens the report page) → skipped again, now on the filled href; comment and test updated
  - minor: unrelated colour-rule comment removed by accident → restored
  - minor: leftover wrapper div around the URL input → removed
  - nit: tests now assert href/link text for every kept link kind (//host, UNC, smb:)
- Issues found / fixed: 4 / 4
- Verification of fixes (coordinator, per "Approved with minor" rule): failing test first for the empty-filled-href case, then GREEN. `node --test src/utils/` 37/37; `npx tsc --noEmit` 0 errors; eslint clean on changed files; `next build` succeeds. Frontend-only change; backend unchanged from base, backend suites skipped.
- Final status: ✅ Approved
