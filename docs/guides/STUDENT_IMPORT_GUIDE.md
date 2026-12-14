# Student import guide (CSV)

**Where:** Web → Students → **Import from CSV** (`/app/school/students/import`).
**Who:** school administrators (`school.students.manage`).

The importer runs in two steps:
1. **Preview** validates every row and saves nothing.
2. **Commit** re-validates against the school's current data, then adds every valid row
   in **one transaction**. Either all of them are saved or none are.

## 1. Prepare the file

Download the template with **Download template**. It is a UTF-8 CSV; spreadsheet programs
can save it as "CSV UTF-8". Columns:

| Column | Required | Accepted values |
|---|---|---|
| `full_name` | **yes** | 2–120 characters |
| `admission_number` | only when automatic numbering is off | letters, digits, `/ _ . -`, max 40; unique in the school |
| `date_of_birth` | no | `YYYY-MM-DD`, `DD/MM/YYYY`, `DD-MM-YYYY` or `DD.MM.YYYY`; between 1950 and today |
| `gender` | no | `female`/`f`/`girl`, `male`/`m`/`boy`, `other`/`o`, `undisclosed` |
| `admission_date` | no | same date formats; defaults to today |
| `class`, `section` | together or not at all | must match an **active** section of the **active academic year** (e.g. `Class 6`, `A`) |
| `roll_number` | no | 1–9999, needs class and section; unique in the section |
| `address` | no | max 500 characters |
| `blood_group` | no | `A+ A- B+ B- AB+ AB- O+ O-` |
| `previous_school` | no | max 200 characters |
| `notes` | no | max 2000 characters |

General rules:
- **Headers** are case-insensitive, and spaces count as underscores.
- **Unknown columns** are ignored, and the preview says so.
- **Blank rows** are skipped.
- **Limits:** 2,000 rows and 2 MB per file. Split larger files.

## 2. Preview

Choose the file. The preview shows a table of every row with its status:
- **Error:** the row will be skipped. The message names the field and says how to fix it.
- **Warning:** the row will be imported, but is worth a look. For example, a section is over capacity, or another student has the same name and date of birth.

**Duplicates are detected both inside the file and against students already in the school:**
- **Admission numbers:** a number already in the school, or repeated within the file, is an **error**.
- **Roll numbers:** a roll number already taken in the section, or repeated within the file, is an **error**.
- **Same person:** a matching name and date of birth, in the school or in the file, is a **warning**. It may be twins or a genuine re-admission, so the administrator decides.

A preview batch lasts **24 hours**. Fix the file and preview again as often as needed. Each
preview is a new batch, and **Discard** throws a batch away.

## 3. Commit

**Import N students** asks for confirmation, then:
1. It locks the batch, and then **re-validates every row against the database as it is now**. A
   colleague may have admitted a student or taken a roll number since the preview. Rows that
   have become invalid are reported and skipped, never half-written.
2. It allocates automatic admission numbers in the same transaction as the inserts. This is
   concurrency-safe: two imports, or an import running alongside a manual admission,
   never produce the same number.
3. It creates each student with an `admitted` history event. Students who have a class and
   section are enrolled from `max(admission_date, year start)`, capped at today, so registers
   for earlier days of the year include them.
4. It audits `student_import.committed`, with counts but without personal data, and deletes
   the batch's stored rows. No second copy of the data is kept.

If anything fails at the database level, the whole commit rolls back and nothing is saved
(`test_csv_commit_is_all_or_nothing`).

## 4. After importing

- **Guardians:** create and verify guardian links in Guardians. Parents see nothing until a
  link is verified.
- **Student sign-in:** create it from the student's profile (**Create sign-in**).
- **Exports:** values beginning with `= + - @` are stored as typed. Every CSV export
  prefixes them with `'` so spreadsheets treat them as text (formula-injection protection).

## Troubleshooting

| Message | Fix |
|---|---|
| "The header row must include full_name" | Keep the template's header row |
| "No active section X in Class Y for 2026-27" | Create the section in Classes & subjects, or fix the spelling |
| "There's no active academic year to enroll into" | Activate a year in Year & settings, or leave class/section empty |
| "Admission number … already exists" | Remove the row (already admitted) or correct the number |
| "The file has more than 2000 rows" | Split the file |
