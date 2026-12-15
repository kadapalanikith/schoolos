# Marks, grading and report card rules

The calculation is in `apps/api/app/services/grading.py` and `report_cards.py`. It uses exact decimals, never floating point. SchoolOS ships **no** grades, pass marks or labels: each school enters its own.

## 1. What a school decides

| Setting | Choices | Starting value |
|---|---|---|
| Grading scheme for the year | 1 to 20 grades: name, starting percentage, optional meaning, optional "counts as a pass" | none |
| Scheme for a subject | Same, replaces the year's scheme for that subject | none |
| Pass marks | Per paper, optional | none |
| Overall result | Pass every subject · total reaches a percentage · not shown | pass every subject |
| Absent | Counts as zero · left out | counts as zero |
| Rank in class | Shown · not shown | not shown |
| Support threshold | Percentage for staff analytics | none |
| Administrator approval | Needed · not needed | needed |

These settings apply to results published afterwards. Each publication stores the rules it used.

## 2. Marks

| Entry | Meaning | Counts in the total |
|---|---|---|
| Marks, 0 to the paper's maximum, at most 2 decimals | The student sat the paper | Yes |
| Absent | Didn't sit it | As zero, or left out, as the school chooses |
| Exempt | Excused by the school | Never |
| No entry | Blocks submission. In a result it shows as "not recorded" | Never |

Zero is a mark. It is never used for absent or exempt.

## 3. One exam

1. **Subject percentage** = 100 × marks ÷ maximum, rounded half up to 2 decimals.
2. **Grade** = the highest grade whose starting percentage is reached. It is looked up from the rounded figure, so the percentage and the grade shown always agree.
3. **Subject pass**: the paper's pass marks if set; otherwise the grade's own setting; otherwise not stated. An absence that counts as zero isn't a pass.
4. **Total** = sum of counted marks over the sum of counted maximums. Its grade comes from the year's scheme.
5. **Overall result**
   - *Every subject*: "not passed" if any judged subject wasn't passed. "Passed" needs every judged subject passed and nothing missing or left out because of an absence.
   - *Overall percentage*: decided only when nothing is missing or left out because of an absence.
   - Otherwise no result is shown. The system doesn't guess.
6. **Rank**, if turned on: among complete results only. Equal percentages share a rank, and the next rank is skipped (1, 2, 2, 4).

### Worked example

Maximum 50 each, pass mark 17.5, grades A 75, B 50, C 35, D 0.

| Student | Mathematics | Science | Total | Grade | Result |
|---|---|---|---|---|---|
| Anu | 45 (90%, A) | 30 (60%, B) | 75/100, 75% | A | Passed |
| Bala | 20 (40%, C) | Absent, counts as zero | 20/100, 20% | D | Not passed |
| Bala, if absences are left out | 20 (40%, C) | Absent | 20/50, 40% | C | None: incomplete |
| Chitra | 10 (20%, D) | 25 (50%, B) | 35/100, 35% | C | Not passed |

The browser test checks the first two rows. `tests/test_m3_grading.py` checks grade limits, rounding and every other rule.

## 4. Report cards

- **Source:** published results only, for the students on the class register on the day of generation who have at least one result. A student who changed section keeps the results from the earlier one.
- **One exam:** the published result is copied as it is.
- **Several exams (up to 6):** each has a weight.
  - Subject percentage = weighted average of that subject's percentages over the exams where it counted.
  - Overall percentage = weighted average of the exam percentages.
  - Exams without a figure are left out and the other weights scale up.
  - Subject pass compares the weighted percentage with the equally weighted pass marks. If a paper has no pass marks, the grade's own setting is used.
  - A missing exam leaves a "passed" undecided.
- **Attendance:** counts and percentage between the two dates chosen, using the M2 rules (TD-038).
- **Words:** teacher's remark, achievements and areas for improvement are written by staff. Nothing is generated.
- **Approval details:** class teacher, the school's signatory, who approved the cards and the version. Signature lines are for signing by hand; there's no digital signature.

## 5. Why old cards never change

| Later change | Effect on a published result or card |
|---|---|
| Marks corrected | None. A new version is published; the old one is kept |
| Grades or pass rules changed | None. The rules are stored with the result |
| Student, school or teacher renamed, logo replaced | None on cards already generated |
| Student moves section or leaves | None |

Database triggers refuse any change to published results and cards. The browser test compares a card's PDF before and after a correction: the files are identical.
