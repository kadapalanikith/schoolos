# Analytics Metrics Dictionary (M5)

Every institutional metric in SchoolOS is computed from authoritative, permission-checked, tenant-isolated database records. Zero decorative or synthetic counters are used.

## 1. School Administration Intelligence (`GET /api/v1/intelligence/admin`)

| Metric | Authoritative Source | Calculation |
|---|---|---|
| `total_students` | `students` | `COUNT(students.id)` within school RLS scope |
| `active_enrollments` | `enrollments` JOIN `students` | `COUNT(DISTINCT student_id)` where `enrollments.status = 'active'` and `students.status = 'active'` (filtered by `academic_year_id`, `class_id`, `section_id`) |
| `new_admissions` | `students` | `COUNT(students.id)` where `DATE(created_at)` is within `[date_from, date_to]` |
| `withdrawals` | `student_status_events` | `COUNT(id)` where `to_status IN ('withdrawn', 'transferred')` and `effective_on` in `[date_from, date_to]` |
| `attendance_rate` | `attendance_records` JOIN `attendance_sessions` | `100 * COUNT(status IN ('present', 'late')) / COUNT(*)` in `[date_from, date_to]`, compared against the immediately preceding window of equal length (`attendance_comparison.delta`) |
| `invoiced_minor` | `fee_ledger_entries` | `SUM(amount_minor)` where `entry_type IN ('invoice', 'cancellation', 'credit')` and `occurred_on` in `[date_from, date_to]` |
| `collected_minor` | `fee_ledger_entries` | `SUM(-amount_minor)` where `entry_type IN ('payment', 'refund', 'reversal')` and `occurred_on` in `[date_from, date_to]` |
| `outstanding_minor` | `fee_invoices` OUTER JOIN `fee_allocations` | `SUM(total_minor - paid - credited)` for `status = 'issued'` where balance > 0 |
| `overdue_minor` | Same as `outstanding_minor` | Filtered by `due_on < school_today` |
| `announcement_ack_rate` | `announcement_recipients` JOIN `announcements` | `100 * COUNT(acknowledged_at IS NOT NULL) / COUNT(*)` for published announcements with `requires_ack = true` |

## 2. Academic Intelligence (`GET /api/v1/intelligence/academic`)

- **Published-only invariant:** Only `exam_results` joined to non-superseded `result_publications` of `exams.status = 'published'` are included.
- **No default ranking:** Respects `academic_settings.show_rank` (default `false`); never exposes classmates' marks or ranks to students/parents.
- **`attendance_vs_academics`:** Groups students into 3 aggregate attendance bands (`90%+`, `75%-89%`, `Below 75%`) and computes mean exam percent and pass rate per band. Never generates individual student risk scores.

## 3. Financial Intelligence (`GET /api/v1/intelligence/finance`)

- **`collection_rate_percent`:** `100 * total_collected_minor / total_invoiced_minor` (null if `total_invoiced_minor == 0`).
- **`upcoming_7d_minor` / `upcoming_30d_minor`:** Sum of open invoice balances with `due_on` between `today` and `today + 7` / `today + 30` days.
- **`reconciliation`:** Counts `(day, method)` pairs across `matched`, `open`, `difference`, and `changed` statuses from `fee_reconciliations` vs actual `fee_payments`/`fee_refunds`.

## 4. Actionable Operational Insights (`GET /api/v1/intelligence/insights`)

All insights are **deterministic and explainable** (no opaque AI):
1. `attendance-period-decline`: 14-day attendance rate dropped `>= 3.0` percentage points vs prior 14 days (min 10 records each).
2. `section-high-absence-*`: Any section with `> 15%` absence rate over the last 14 days (min 5 records).
3. `announcement-low-ack-*`: Published `requires_ack` announcement older than 24h with `< 60%` acknowledgement rate.
4. `worker-failed-jobs`: One or more `background_jobs` in `status = 'failed'`.
5. `finance-upcoming-dues`: Open issued invoices due within 7 days.
6. `finance-collection-lag`: Last 30-day net collections `< 85%` of prior 30-day net collections.
