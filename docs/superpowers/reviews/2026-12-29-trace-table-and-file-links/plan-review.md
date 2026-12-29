# Plan: Trace table card and file:// document links

- Spec compliance: ✅ Approved with minor — 2 minor findings (file:C:/ copy path; backend fixture lacked cell colour rules) plus 1 UX note (fixed 520px card height). All fixed.
- Code quality: ✅ Approved with minor — 1 medium, 5 low, 3 nits (base SHA: fd67a16, head SHA: e058f99). All fixed:
  - medium: copy failure only announced to screen readers → the single status live region is now visible, failure shows the path as selectable text
  - low: copy result could land on a newly selected row → result dropped when the trace row changed
  - low: inconsistent sort comparator on mixed number/text columns → fixed group order (numbers, text, empty), direction applies within a group
  - low (security): file: server could come from a {{placeholder}} (NTLM to an attacker host) → rejected in both isSafeHref (also applied to the link template at runtime) and isSafeLinkTemplate
  - low: filePathForCopy kept ?/# and mishandled file:C:/ → fixed
  - low: no hint when the 1000-row limit was hit → note shown; limit shared via ROW_DETAIL_QUERY_LIMIT
  - nits: pageTableRows returns the clamped page; key comment softened; button keeps a fixed name so success is announced once
- Issues found / fixed: 12 / 12
- Verification of fixes (coordinator, per "Approved with minor" rule): new failing tests first (href table cases, filePathForCopy, mixed-column sort, pageTableRows page), then GREEN.
  - Frontend: `node --test src/utils/` 40/40; `npx tsc --noEmit` 0 errors; eslint clean on changed files; `next build` succeeds.
  - Backend: test_row_detail_config OK; test_reports_excel_nested, test_reports_filter_sql, test_usage_report, test_report_test_checks, test_report_test_schedule all OK.
  - Rendered check: temporary page in headless Edge (removed afterwards) — table card full width under the trace card, row/cell colours applied, paging "1-25 / 30", card shrinks for 3 rows with pager visible, one copy button for the file:// link only, one live region; no hydration errors (only failed fetches, no backend running).
- Final status: ✅ Approved
