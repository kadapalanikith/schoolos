# Attendance and QR check-in security (TD-037)

## Threat model

| Threat | Mitigation |
|---|---|
| A student marks a friend present with the friend's phone or account | Out of scope for the protocol. Accounts are personal, and the roster shows *who* checked in and when, with source `qr`. The teacher sees the live roster and can correct marks with a reason. Device binding, geofencing and liveness checks are **not** implemented (see Residual risks). |
| A photo of the code is shared to students who are not in the room | The token rotates every `qr_token_seconds` (default 30 s, range 10–120). The current and previous windows are accepted, so a code is valid for at most two windows. The session's QR window (`qr_session_minutes`, default 15, range 1–120) ends check-in entirely. |
| A forged or edited token | HMAC-SHA256 signature (128-bit tag), compared in constant time. Future windows are rejected. |
| A token replayed in another school, or for another register | The signature covers the school id, session id and window. Its key is derived from the server secret *and the session's random nonce*. A token from school A verifies against nothing in school B (`test_token_from_another_school_is_useless`). |
| A leaked code during an active session | The teacher presses **Restart QR**, which generates a new nonce. Every token issued earlier stops verifying at once. |
| The code is treated as identity | It never is. Attendance is recorded for the **authenticated** student who submits it, and only if that student is active and enrolled in the session's section on the session's date. |
| A non-student scans (a teacher, a parent, a stolen staff session) | `attendance.qr.check_in` is held only by the student role. Teacher and parent scans get **403**. |
| Duplicate scans, or a scan racing the teacher's marking | `uq_attendance_records_once (session, student)` plus `INSERT … ON CONFLICT DO NOTHING` under a `FOR SHARE` lock on the session. Six concurrent scans produce one record (`test_concurrent_scans_create_one_record`). A repeat scan returns `already_recorded` and never changes an existing mark. |
| Brute-forcing tokens, or flooding the endpoint | Rate limit of 12 check-ins per user per minute. A malformed token is rejected before any database work. |
| A check-in after the register is closed | `session_closed` (409). Closing also ends the QR window. |
| Probing which sessions exist | Unknown, cross-school and bad-signature tokens all return the same `qr_invalid` (400). |

## Token format

```
SOSQR1.<session uuid hex>.<window>.<base64url HMAC-SHA256[:16]>
window    = floor(unix_time / qr_token_seconds)
signature = HMAC(key = HMAC(derive_key("qr-attendance"), session.qr_nonce),
                 msg = "qr1|<school_id>|<session_id>|<window>")
```

`app/services/qr.py` handles issuing and verifying tokens. The endpoint is
`POST /api/v1/attendance/qr/check-in` in `app/api/v1/attendance.py`.

## Check-in decision order

1. The caller is a signed-in **student** (`attendance.qr.check_in`); otherwise 403.
2. Rate limit: otherwise 429.
3. The token parses: otherwise `qr_invalid`.
4. The session exists **in the caller's school**, and the signature verifies with that school's id and the session's nonce: otherwise `qr_invalid`.
5. The session is not closed: otherwise `session_closed`.
6. QR check-in was started for this session, the token's window is current or previous, and the session's QR window hasn't ended: otherwise `qr_expired`. (Asking for a code for a register that isn't in QR mode returns `qr_not_enabled` to the teacher.)
7. The student is active: otherwise `student_inactive`. The student is on this register (their enrollment covers the date): otherwise `not_on_register`.
8. Insert the record if it is absent. Status is `late` if the scan comes after the start time plus `late_after_minutes`; otherwise `present`. Source is `qr`.

**Every denial** in steps 4–7 is written to the audit log **in its own transaction** as
`attendance.qr_check_in` with outcome `denied`, the reason and the session, so it survives the rolled-back
request. A successful first check-in is audited as `attendance.qr_check_in`.

## Teacher side

- **Start QR check-in** switches the register to QR mode and opens the window.
- The code is rendered locally (no third-party QR service). It refreshes itself before each
  rotation, and the live roster polls so the teacher can watch arrivals.
- **Teacher-assisted fallback:** for a student with no phone, a broken camera or a failed
  scan, the teacher marks them by hand. Source `teacher_assisted` is recorded
  (`test_teacher_assisted_fallback_in_qr_session`).
- **Close register** stops QR check-in and marks everyone unmarked `absent` (or `excused`
  if they are on approved leave).

## Student side (mobile)

- The **Scan class QR** screen uses `expo-camera`. It asks for permission with an explanation.
  If permission is denied, it says so and offers **Open settings**.
- It ignores any barcode that doesn't start with `SOSQR1.`, so a random QR code never
  triggers a request.
- It shows success **only after the server confirms**: either `recorded` or
  `already_recorded`, with the section and status. Every error code maps to a plain
  message, and network failures say that nothing was recorded and offer to retry.

## Manual attendance controls

- Teachers can open and mark registers only for sections they are assigned to. This is
  checked on the server for every request; administrators can mark any section.
- After closing, every change needs a reason and creates an append-only
  `attendance_corrections` row. The runtime role is granted only `SELECT, INSERT` on that table, so
  history can't be rewritten (`test_history_tables_are_append_only`). Teachers can correct their own sections for 7 days; administrators at any
  time.
- Parents see only verified children, and students only themselves. Another child's id
  returns 404.

## Residual risks (accepted for M2, tracked as TD-037 follow-ups)

1. **Proxy check-in by a classmate holding someone else's unlocked phone.** Future
   mitigations: device binding, per-student signed challenges, or a teacher spot check.
   The teacher-visible live roster is the M2 control.
2. **Remote relay within one window** (a student in the room streams the code live to a friend
   outside). Mitigations: geofencing or Wi-Fi/BLE proximity. These are not built, and would
   need consent and privacy review.
3. **Clock skew.** Windows use server time only; the client never supplies a time.
4. **Not verified on physical devices.** The scanner compiled into the Android bundle,
   but no camera scan has been performed on a real device or emulator.

## Recommendations for proxy check-in and live relay

A valid code shows only that a signed-in student account submitted it in time. It does **not** prove who held the phone or where they were.

| Option | Helps against | Cost and concern | Recommendation |
|---|---|---|---|
| Teacher compares the live roster with the room before closing | Both | A minute per class | **Use in any pilot**; make it a written rule |
| Show the number checked in beside a head count the teacher enters | Both | Small change, no new personal data | Build next |
| Teacher calls a few checked-in names at random | Both | None | Use in any pilot |
| Shorter rotation (10–15 s) and a shorter check-in window | Relay | Slow phones may miss a code | Test on real devices first; already a school setting |
| Flag one device checking in several students | Borrowed phone | A device identifier for children; shared family phones | Privacy and usability assessment first |
| Location, Wi-Fi or Bluetooth proximity | Relay | Location data about children; poor indoor accuracy | Not recommended without legal advice and an assessment |
| Face or fingerprint checks | Both | Biometrics of children | Do not build |

Schools that need certainty should use the teacher-marked register.
