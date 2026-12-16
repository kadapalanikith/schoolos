"""M3 academic experience: assignments and submissions, examinations, marks, grading,
result snapshots, report cards, in-app notifications and the background job queue.

The same rules as M2 apply to every table: FORCE row-level security, composite
(school_id, ...) foreign keys, and history that the application can't rewrite. In addition the
database itself guarantees that
- two sittings never share a section, room or invigilator at the same time;
- a mark is never negative, above the paper's maximum, or changed while its register is locked;
- a register only moves along the approval workflow;
- published results and published report cards never change (a correction is a new version).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-16
"""

import re
from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "schoolos_app"

TABLES = (
    "academic_settings",
    "grading_schemes",
    "assignments",
    "submissions",
    "submission_events",
    "academic_files",
    "exam_types",
    "exams",
    "exam_papers",
    "exam_sittings",
    "exam_schedule_changes",
    "exam_marks",
    "marks_history",
    "result_publications",
    "exam_results",
    "report_card_runs",
    "report_card_exams",
    "report_cards",
    "notifications",
    "background_jobs",
)
APPEND_ONLY = (
    "submission_events",
    "exam_schedule_changes",
    "marks_history",
    "exam_results",
    "report_card_exams",
)
# Unpublished work (draft assignments, files on unsubmitted work, papers without marks) and
# messages past their retention period. Everything else can only be cancelled or superseded.
DELETABLE = (
    "assignments",
    "academic_files",
    "exam_papers",
    "exam_sittings",
    "notifications",
    "background_jobs",
)

TS = """
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
"""
CREATED = "created_at timestamptz NOT NULL DEFAULT now()"
ID = "id uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY"
SCHOOL = "school_id uuid NOT NULL REFERENCES schools (id) ON DELETE RESTRICT"


def _sql(block: str) -> None:
    """Execute statements one at a time (asyncpg cannot run multi-statement strings).
    Semicolons inside $$ bodies are respected."""
    block = re.sub(r"--[^\n]*", "", block)
    statements, current, in_dollar = [], [], False
    for part in re.split(r"(\$\$|;)", block):
        if part == "$$":
            in_dollar = not in_dollar
        if part == ";" and not in_dollar:
            statements.append("".join(current))
            current = []
            continue
        current.append(part)
    statements.append("".join(current))
    for stmt in statements:
        if stmt.strip():
            op.execute(stmt)


def upgrade() -> None:
    _sql(
        f"""
        -- Targets for the composite foreign keys below.
        ALTER TABLE terms ADD CONSTRAINT uq_terms_school_year_id UNIQUE (school_id, academic_year_id, id);
        ALTER TABLE sections ADD CONSTRAINT uq_sections_school_year_class_id
          UNIQUE (school_id, academic_year_id, class_id, id);

        CREATE TABLE academic_settings (
          school_id uuid NOT NULL PRIMARY KEY REFERENCES schools (id) ON DELETE RESTRICT,
          approval_required boolean NOT NULL DEFAULT true,
          result_rule varchar(14) NOT NULL DEFAULT 'all_subjects',
          overall_pass_percent numeric(5,2),
          absent_counts_as_zero boolean NOT NULL DEFAULT true,
          show_rank boolean NOT NULL DEFAULT false,
          show_attendance boolean NOT NULL DEFAULT true,
          show_remarks boolean NOT NULL DEFAULT true,
          parents_see_feedback boolean NOT NULL DEFAULT true,
          max_file_mb smallint NOT NULL DEFAULT 5,
          allowed_file_types varchar(10)[] NOT NULL DEFAULT '{{pdf,image,document,text}}',
          support_below_percent numeric(5,2),
          signatory_name varchar(120),
          signatory_title varchar(80),
          report_footer varchar(300),
          accent_color varchar(7) NOT NULL DEFAULT '#175647',
          logo bytea,
          logo_type varchar(20),
          updated_by uuid,
          {TS},
          CONSTRAINT ck_academic_settings_rule_valid CHECK (result_rule IN ('all_subjects', 'overall', 'none')),
          CONSTRAINT ck_academic_settings_overall_valid CHECK (
            (overall_pass_percent IS NULL OR overall_pass_percent BETWEEN 0 AND 100)
            AND (result_rule <> 'overall' OR overall_pass_percent IS NOT NULL)),
          CONSTRAINT ck_academic_settings_support_valid CHECK (
            support_below_percent IS NULL OR support_below_percent BETWEEN 0 AND 100),
          CONSTRAINT ck_academic_settings_files_valid CHECK (max_file_mb BETWEEN 1 AND 5
            AND allowed_file_types <@ '{{pdf,image,document,text}}'::varchar(10)[]),
          CONSTRAINT ck_academic_settings_accent_valid CHECK (accent_color ~ '^#[0-9a-fA-F]{{6}}$'),
          CONSTRAINT ck_academic_settings_logo_valid CHECK (
            (logo IS NULL) = (logo_type IS NULL) AND (logo IS NULL OR octet_length(logo) <= 262144))
        );

        CREATE TABLE grading_schemes (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          subject_id uuid,
          name varchar(80) NOT NULL,
          bands jsonb NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'active',
          created_by uuid,
          {TS},
          CONSTRAINT fk_grading_schemes_year FOREIGN KEY (school_id, academic_year_id)
            REFERENCES academic_years (school_id, id),
          CONSTRAINT fk_grading_schemes_subject FOREIGN KEY (school_id, subject_id) REFERENCES subjects (school_id, id),
          CONSTRAINT ck_grading_schemes_bands_valid CHECK (
            jsonb_typeof(bands) = 'array' AND jsonb_array_length(bands) BETWEEN 1 AND 20),
          CONSTRAINT ck_grading_schemes_status_valid CHECK (status IN ('active', 'archived'))
        );
        -- One scheme in force for the whole year, and at most one per subject.
        CREATE UNIQUE INDEX uq_grading_schemes_active ON grading_schemes (school_id, academic_year_id, subject_id)
          NULLS NOT DISTINCT WHERE status = 'active';
        """
    )

    # ---- assignments ------------------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE assignments (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          section_id uuid NOT NULL,
          subject_id uuid NOT NULL,
          title varchar(160) NOT NULL,
          instructions text NOT NULL DEFAULT '',
          issued_on date NOT NULL,
          due_at timestamptz NOT NULL,
          max_marks numeric(6,2),
          allow_late boolean NOT NULL DEFAULT false,
          late_until timestamptz,
          allow_resubmission boolean NOT NULL DEFAULT true,
          accepts_text boolean NOT NULL DEFAULT true,
          accepts_files boolean NOT NULL DEFAULT true,
          max_files smallint NOT NULL DEFAULT 3,
          release_mode varchar(10) NOT NULL DEFAULT 'on_review',
          released_at timestamptz,
          status varchar(10) NOT NULL DEFAULT 'draft',
          published_at timestamptz,
          closed_at timestamptz,
          created_by_user_id uuid NOT NULL,
          created_by_membership_id uuid,
          {TS},
          CONSTRAINT uq_assignments_school_id_id UNIQUE (school_id, id),
          CONSTRAINT fk_assignments_section FOREIGN KEY (school_id, academic_year_id, section_id)
            REFERENCES sections (school_id, academic_year_id, id),
          CONSTRAINT fk_assignments_subject FOREIGN KEY (school_id, subject_id) REFERENCES subjects (school_id, id),
          CONSTRAINT fk_assignments_author FOREIGN KEY (school_id, created_by_membership_id)
            REFERENCES memberships (school_id, id),
          CONSTRAINT ck_assignments_title CHECK (length(btrim(title)) >= 2),
          CONSTRAINT ck_assignments_marks_valid CHECK (max_marks IS NULL OR max_marks > 0),
          CONSTRAINT ck_assignments_late_valid CHECK (late_until IS NULL OR (allow_late AND late_until > due_at)),
          CONSTRAINT ck_assignments_accepts CHECK (accepts_text OR accepts_files),
          CONSTRAINT ck_assignments_max_files_valid CHECK (max_files BETWEEN 1 AND 5),
          CONSTRAINT ck_assignments_release_valid CHECK (release_mode IN ('on_review', 'together')),
          CONSTRAINT ck_assignments_status_valid CHECK (status IN ('draft', 'published', 'closed')),
          CONSTRAINT ck_assignments_published CHECK ((status = 'draft') = (published_at IS NULL))
        );
        CREATE INDEX ix_assignments_section ON assignments (school_id, section_id, status, due_at);
        CREATE INDEX ix_assignments_due ON assignments (school_id, due_at);

        CREATE TABLE submissions (
          {ID}, {SCHOOL},
          assignment_id uuid NOT NULL,
          student_id uuid NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'draft',
          body text NOT NULL DEFAULT '',
          attempt smallint NOT NULL DEFAULT 1,
          is_late boolean NOT NULL DEFAULT false,
          submitted_at timestamptz,
          marks numeric(6,2),
          feedback text,
          reviewed_by_user_id uuid,
          reviewed_at timestamptz,
          released_at timestamptz,
          {TS},
          CONSTRAINT uq_submissions_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_submissions_once UNIQUE (school_id, assignment_id, student_id),
          CONSTRAINT fk_submissions_assignment FOREIGN KEY (school_id, assignment_id)
            REFERENCES assignments (school_id, id),
          CONSTRAINT fk_submissions_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT ck_submissions_status_valid CHECK (status IN ('draft', 'submitted', 'returned', 'reviewed')),
          CONSTRAINT ck_submissions_marks_valid CHECK (marks IS NULL OR marks >= 0),
          CONSTRAINT ck_submissions_submitted CHECK (status = 'draft' OR submitted_at IS NOT NULL),
          CONSTRAINT ck_submissions_reviewed CHECK (status <> 'reviewed' OR reviewed_at IS NOT NULL)
        );
        CREATE INDEX ix_submissions_student ON submissions (school_id, student_id);

        CREATE TABLE submission_events (
          {ID}, {SCHOOL},
          submission_id uuid NOT NULL,
          event varchar(12) NOT NULL,
          attempt smallint NOT NULL,
          body text,
          files jsonb NOT NULL DEFAULT '[]'::jsonb,
          marks numeric(6,2),
          feedback text,
          actor_user_id uuid,
          {CREATED},
          CONSTRAINT fk_submission_events_submission FOREIGN KEY (school_id, submission_id)
            REFERENCES submissions (school_id, id),
          CONSTRAINT ck_submission_events_event_valid CHECK (event IN ('submitted', 'returned', 'reviewed', 'released'))
        );
        CREATE INDEX ix_submission_events_submission ON submission_events (school_id, submission_id, created_at);

        CREATE TABLE academic_files (
          {ID}, {SCHOOL},
          assignment_id uuid,
          submission_id uuid,
          file_name varchar(160) NOT NULL,
          content_type varchar(100) NOT NULL,
          byte_size integer NOT NULL,
          sha256 varchar(64) NOT NULL,
          data bytea NOT NULL,
          uploaded_by uuid NOT NULL,
          {CREATED},
          CONSTRAINT fk_academic_files_assignment FOREIGN KEY (school_id, assignment_id)
            REFERENCES assignments (school_id, id),
          CONSTRAINT fk_academic_files_submission FOREIGN KEY (school_id, submission_id)
            REFERENCES submissions (school_id, id),
          CONSTRAINT ck_academic_files_owner CHECK ((assignment_id IS NULL) <> (submission_id IS NULL)),
          CONSTRAINT ck_academic_files_size_valid CHECK (
            byte_size BETWEEN 1 AND 5242880 AND octet_length(data) = byte_size)
        );
        CREATE INDEX ix_academic_files_assignment ON academic_files (school_id, assignment_id);
        CREATE INDEX ix_academic_files_submission ON academic_files (school_id, submission_id);
        """
    )

    # ---- examinations -------------------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE exam_types (
          {ID}, {SCHOOL},
          name varchar(60) NOT NULL,
          description varchar(200),
          sort_order smallint NOT NULL DEFAULT 0,
          status varchar(10) NOT NULL DEFAULT 'active',
          {TS},
          CONSTRAINT uq_exam_types_school_id_id UNIQUE (school_id, id),
          CONSTRAINT ck_exam_types_status_valid CHECK (status IN ('active', 'inactive'))
        );
        CREATE UNIQUE INDEX uq_exam_types_name ON exam_types (school_id, lower(name));

        CREATE TABLE exams (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          term_id uuid,
          exam_type_id uuid NOT NULL,
          name varchar(120) NOT NULL,
          starts_on date NOT NULL,
          ends_on date NOT NULL,
          instructions text,
          status varchar(10) NOT NULL DEFAULT 'draft',
          schedule_version integer NOT NULL DEFAULT 0,
          published_at timestamptz,
          published_by uuid,
          cancelled_reason text,
          created_by uuid,
          {TS},
          CONSTRAINT uq_exams_school_year_id UNIQUE (school_id, academic_year_id, id),
          CONSTRAINT uq_exams_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_exams_year_name UNIQUE (school_id, academic_year_id, name),
          CONSTRAINT fk_exams_year FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years (school_id, id),
          CONSTRAINT fk_exams_term FOREIGN KEY (school_id, academic_year_id, term_id)
            REFERENCES terms (school_id, academic_year_id, id),
          CONSTRAINT fk_exams_type FOREIGN KEY (school_id, exam_type_id) REFERENCES exam_types (school_id, id),
          CONSTRAINT ck_exams_range_valid CHECK (ends_on >= starts_on AND ends_on - starts_on <= 120),
          CONSTRAINT ck_exams_status_valid CHECK (status IN ('draft', 'published', 'cancelled')),
          CONSTRAINT ck_exams_published CHECK (status <> 'published' OR published_at IS NOT NULL)
        );

        CREATE TABLE exam_papers (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          exam_id uuid NOT NULL,
          class_id uuid NOT NULL,
          subject_id uuid NOT NULL,
          max_marks numeric(6,2) NOT NULL,
          pass_marks numeric(6,2),
          syllabus text,
          {TS},
          CONSTRAINT uq_exam_papers_class_id UNIQUE (school_id, id, exam_id, academic_year_id, class_id),
          CONSTRAINT uq_exam_papers_subject UNIQUE (school_id, exam_id, class_id, subject_id),
          CONSTRAINT fk_exam_papers_exam FOREIGN KEY (school_id, academic_year_id, exam_id)
            REFERENCES exams (school_id, academic_year_id, id),
          -- The subject must be one the class studies that year.
          CONSTRAINT fk_exam_papers_class_subject FOREIGN KEY (school_id, academic_year_id, class_id, subject_id)
            REFERENCES class_subjects (school_id, academic_year_id, class_id, subject_id),
          CONSTRAINT ck_exam_papers_marks_valid CHECK (
            max_marks > 0 AND (pass_marks IS NULL OR pass_marks BETWEEN 0 AND max_marks))
        );

        CREATE TABLE exam_sittings (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          exam_id uuid NOT NULL,
          paper_id uuid NOT NULL,
          class_id uuid NOT NULL,
          section_id uuid NOT NULL,
          held_on date,
          starts_at time,
          ends_at time,
          -- NULL while there is no date: tsrange(NULL, NULL) would mean "always" and clash.
          during tsrange GENERATED ALWAYS AS (
            CASE WHEN held_on IS NOT NULL THEN tsrange(held_on + starts_at, held_on + ends_at) END) STORED,
          room_id uuid,
          invigilator_membership_id uuid,
          invigilator_role varchar(20) NOT NULL DEFAULT 'teacher',
          status varchar(10) NOT NULL DEFAULT 'active',
          marks_status varchar(12) NOT NULL DEFAULT 'draft',
          submitted_by uuid,
          submitted_at timestamptz,
          approved_by uuid,
          approved_at timestamptz,
          {TS},
          CONSTRAINT uq_exam_sittings_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_exam_sittings_paper_id UNIQUE (school_id, id, paper_id),
          CONSTRAINT uq_exam_sittings_section UNIQUE (school_id, paper_id, section_id),
          CONSTRAINT fk_exam_sittings_paper FOREIGN KEY (school_id, paper_id, exam_id, academic_year_id, class_id)
            REFERENCES exam_papers (school_id, id, exam_id, academic_year_id, class_id),
          -- The section must belong to the paper's class and year.
          CONSTRAINT fk_exam_sittings_section FOREIGN KEY (school_id, academic_year_id, class_id, section_id)
            REFERENCES sections (school_id, academic_year_id, class_id, id),
          CONSTRAINT fk_exam_sittings_room FOREIGN KEY (school_id, room_id) REFERENCES rooms (school_id, id),
          CONSTRAINT fk_exam_sittings_invigilator FOREIGN KEY (school_id, invigilator_membership_id, invigilator_role)
            REFERENCES memberships (school_id, id, role),
          CONSTRAINT ck_exam_sittings_invigilator_role CHECK (invigilator_role = 'teacher'),
          CONSTRAINT ck_exam_sittings_time_valid CHECK (
            (held_on IS NULL AND starts_at IS NULL AND ends_at IS NULL)
            OR (held_on IS NOT NULL AND starts_at IS NOT NULL AND ends_at IS NOT NULL AND ends_at > starts_at)),
          CONSTRAINT ck_exam_sittings_status_valid CHECK (status IN ('active', 'cancelled')),
          CONSTRAINT ck_exam_sittings_marks_status_valid CHECK (
            marks_status IN ('draft', 'submitted', 'under_review', 'approved', 'published', 'reopened')),
          CONSTRAINT ex_exam_sittings_section EXCLUDE USING gist (
            school_id WITH =, section_id WITH =, during WITH &&) WHERE (status = 'active') DEFERRABLE,
          CONSTRAINT ex_exam_sittings_room EXCLUDE USING gist (
            school_id WITH =, room_id WITH =, during WITH &&) WHERE (status = 'active') DEFERRABLE,
          CONSTRAINT ex_exam_sittings_invigilator EXCLUDE USING gist (
            school_id WITH =, invigilator_membership_id WITH =, during WITH &&) WHERE (status = 'active') DEFERRABLE
        );
        CREATE INDEX ix_exam_sittings_exam ON exam_sittings (school_id, exam_id, section_id);
        CREATE INDEX ix_exam_sittings_section_day ON exam_sittings (school_id, section_id, held_on);

        CREATE TABLE exam_schedule_changes (
          {ID}, {SCHOOL},
          exam_id uuid NOT NULL,
          sitting_id uuid,
          schedule_version integer NOT NULL,
          before jsonb,
          after jsonb,
          reason text NOT NULL,
          actor_user_id uuid NOT NULL,
          {CREATED},
          CONSTRAINT fk_exam_schedule_changes_exam FOREIGN KEY (school_id, exam_id) REFERENCES exams (school_id, id),
          CONSTRAINT ck_exam_schedule_changes_reason CHECK (length(btrim(reason)) >= 3)
        );
        CREATE INDEX ix_exam_schedule_changes_exam ON exam_schedule_changes (school_id, exam_id, created_at);

        CREATE TABLE exam_marks (
          {ID}, {SCHOOL},
          sitting_id uuid NOT NULL,
          paper_id uuid NOT NULL,
          student_id uuid NOT NULL,
          status varchar(8) NOT NULL,
          marks numeric(6,2),
          remark varchar(300),
          revision integer NOT NULL DEFAULT 1,
          entered_by uuid NOT NULL,
          {TS},
          CONSTRAINT uq_exam_marks_once UNIQUE (school_id, sitting_id, student_id),
          -- One mark per student per paper, even if the student changes section.
          CONSTRAINT uq_exam_marks_paper_student UNIQUE (school_id, paper_id, student_id),
          CONSTRAINT fk_exam_marks_sitting FOREIGN KEY (school_id, sitting_id, paper_id)
            REFERENCES exam_sittings (school_id, id, paper_id),
          CONSTRAINT fk_exam_marks_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT ck_exam_marks_status_valid CHECK (status IN ('scored', 'absent', 'exempt')),
          CONSTRAINT ck_exam_marks_scored CHECK ((status = 'scored') = (marks IS NOT NULL)),
          CONSTRAINT ck_exam_marks_positive CHECK (marks IS NULL OR marks >= 0)
        );
        CREATE INDEX ix_exam_marks_student ON exam_marks (school_id, student_id);

        CREATE TABLE marks_history (
          {ID}, {SCHOOL},
          sitting_id uuid NOT NULL,
          student_id uuid,
          event varchar(12) NOT NULL,
          from_status varchar(12),
          to_status varchar(12),
          from_marks numeric(6,2),
          to_marks numeric(6,2),
          reason text,
          actor_user_id uuid NOT NULL,
          actor_role varchar(20),
          {CREATED},
          CONSTRAINT fk_marks_history_sitting FOREIGN KEY (school_id, sitting_id) REFERENCES exam_sittings (school_id, id),
          CONSTRAINT ck_marks_history_event_valid CHECK (event IN ('mark', 'workflow')),
          CONSTRAINT ck_marks_history_student CHECK ((event = 'mark') = (student_id IS NOT NULL))
        );
        CREATE INDEX ix_marks_history_sitting ON marks_history (school_id, sitting_id, created_at);

        CREATE TABLE result_publications (
          {ID}, {SCHOOL},
          exam_id uuid NOT NULL,
          section_id uuid NOT NULL,
          version integer NOT NULL,
          rules jsonb NOT NULL,
          reason text,
          published_by uuid NOT NULL,
          published_at timestamptz NOT NULL DEFAULT now(),
          superseded_at timestamptz,
          CONSTRAINT uq_result_publications_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_result_publications_exam_id UNIQUE (school_id, id, exam_id, section_id),
          CONSTRAINT uq_result_publications_version UNIQUE (school_id, exam_id, section_id, version),
          CONSTRAINT fk_result_publications_exam FOREIGN KEY (school_id, exam_id) REFERENCES exams (school_id, id),
          CONSTRAINT fk_result_publications_section FOREIGN KEY (school_id, section_id) REFERENCES sections (school_id, id)
        );
        CREATE UNIQUE INDEX uq_result_publications_current ON result_publications (school_id, exam_id, section_id)
          WHERE superseded_at IS NULL;

        CREATE TABLE exam_results (
          {ID}, {SCHOOL},
          publication_id uuid NOT NULL,
          exam_id uuid NOT NULL,
          section_id uuid NOT NULL,
          student_id uuid NOT NULL,
          subjects jsonb NOT NULL,
          obtained numeric(8,2) NOT NULL,
          maximum numeric(8,2) NOT NULL,
          percent numeric(5,2),
          grade varchar(20),
          result varchar(4),
          rank integer,
          {CREATED},
          CONSTRAINT uq_exam_results_once UNIQUE (school_id, publication_id, student_id),
          CONSTRAINT fk_exam_results_publication FOREIGN KEY (school_id, publication_id, exam_id, section_id)
            REFERENCES result_publications (school_id, id, exam_id, section_id),
          CONSTRAINT fk_exam_results_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT ck_exam_results_result_valid CHECK (result IS NULL OR result IN ('pass', 'fail')),
          CONSTRAINT ck_exam_results_totals_valid CHECK (obtained >= 0 AND obtained <= maximum)
        );
        CREATE INDEX ix_exam_results_student ON exam_results (school_id, student_id);
        """
    )

    # ---- report cards, notifications, jobs ------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE report_card_runs (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          term_id uuid,
          section_id uuid NOT NULL,
          title varchar(120) NOT NULL,
          version integer NOT NULL DEFAULT 1,
          previous_run_id uuid,
          status varchar(10) NOT NULL DEFAULT 'draft',
          attendance_from date,
          attendance_to date,
          layout jsonb NOT NULL,
          reason text,
          created_by uuid NOT NULL,
          published_by uuid,
          published_at timestamptz,
          {TS},
          CONSTRAINT uq_report_card_runs_school_id_id UNIQUE (school_id, id),
          CONSTRAINT fk_report_card_runs_section FOREIGN KEY (school_id, academic_year_id, section_id)
            REFERENCES sections (school_id, academic_year_id, id),
          CONSTRAINT fk_report_card_runs_term FOREIGN KEY (school_id, academic_year_id, term_id)
            REFERENCES terms (school_id, academic_year_id, id),
          CONSTRAINT fk_report_card_runs_previous FOREIGN KEY (school_id, previous_run_id)
            REFERENCES report_card_runs (school_id, id),
          CONSTRAINT ck_report_card_runs_status_valid CHECK (
            status IN ('draft', 'in_review', 'published', 'superseded', 'discarded')),
          CONSTRAINT ck_report_card_runs_published CHECK (
            status NOT IN ('published', 'superseded') OR (published_at IS NOT NULL AND published_by IS NOT NULL))
        );
        CREATE INDEX ix_report_card_runs_section ON report_card_runs (school_id, section_id, status);
        CREATE UNIQUE INDEX uq_report_card_runs_live ON report_card_runs (school_id, section_id, lower(title), version)
          WHERE status <> 'discarded';

        CREATE TABLE report_card_exams (
          {ID}, {SCHOOL},
          run_id uuid NOT NULL,
          exam_id uuid NOT NULL,
          publication_id uuid NOT NULL,
          weight numeric(5,2) NOT NULL,
          position smallint NOT NULL,
          CONSTRAINT uq_report_card_exams_once UNIQUE (school_id, run_id, exam_id),
          CONSTRAINT fk_report_card_exams_run FOREIGN KEY (school_id, run_id) REFERENCES report_card_runs (school_id, id),
          CONSTRAINT fk_report_card_exams_publication FOREIGN KEY (school_id, publication_id)
            REFERENCES result_publications (school_id, id),
          CONSTRAINT fk_report_card_exams_exam FOREIGN KEY (school_id, exam_id) REFERENCES exams (school_id, id),
          CONSTRAINT ck_report_card_exams_weight_valid CHECK (weight > 0 AND weight <= 100)
        );

        CREATE TABLE report_cards (
          {ID}, {SCHOOL},
          run_id uuid NOT NULL,
          student_id uuid NOT NULL,
          data jsonb NOT NULL,
          teacher_remark varchar(600),
          achievements varchar(600),
          improvements varchar(600),
          revision integer NOT NULL DEFAULT 1,
          remarks_by uuid,
          {TS},
          CONSTRAINT uq_report_cards_once UNIQUE (school_id, run_id, student_id),
          CONSTRAINT fk_report_cards_run FOREIGN KEY (school_id, run_id) REFERENCES report_card_runs (school_id, id),
          CONSTRAINT fk_report_cards_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id)
        );
        CREATE INDEX ix_report_cards_student ON report_cards (school_id, student_id);

        CREATE TABLE notifications (
          {ID}, {SCHOOL},
          membership_id uuid NOT NULL,
          kind varchar(30) NOT NULL,
          title varchar(160) NOT NULL,
          body varchar(400) NOT NULL,
          link varchar(200),
          dedupe_key varchar(160) NOT NULL,
          read_at timestamptz,
          {CREATED},
          CONSTRAINT uq_notifications_once UNIQUE (school_id, membership_id, dedupe_key),
          CONSTRAINT fk_notifications_membership FOREIGN KEY (school_id, membership_id)
            REFERENCES memberships (school_id, id),
          CONSTRAINT ck_notifications_link_valid CHECK (link IS NULL OR link ~ '^/[A-Za-z0-9/_?=&.-]*$')
        );
        CREATE INDEX ix_notifications_inbox ON notifications (school_id, membership_id, created_at DESC);

        CREATE TABLE background_jobs (
          {ID}, {SCHOOL},
          kind varchar(40) NOT NULL,
          payload jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          dedupe_key varchar(160) NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'queued',
          run_at timestamptz NOT NULL DEFAULT now(),
          attempts smallint NOT NULL DEFAULT 0,
          max_attempts smallint NOT NULL DEFAULT 6,
          locked_until timestamptz,
          last_error varchar(200),
          finished_at timestamptz,
          {TS},
          CONSTRAINT uq_background_jobs_once UNIQUE (school_id, dedupe_key),
          CONSTRAINT ck_background_jobs_status_valid CHECK (status IN ('queued', 'running', 'done', 'failed'))
        );
        CREATE INDEX ix_background_jobs_due ON background_jobs (run_at) WHERE status IN ('queued', 'running');
        """
    )

    # ---- guards ---------------------------------------------------------------------------------
    _sql(
        """
        CREATE FUNCTION app.guard_exam_paper() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF (NEW.max_marks, NEW.subject_id, NEW.class_id, NEW.exam_id)
               IS DISTINCT FROM (OLD.max_marks, OLD.subject_id, OLD.class_id, OLD.exam_id)
             AND EXISTS (SELECT 1 FROM exam_marks m WHERE m.school_id = OLD.school_id AND m.paper_id = OLD.id) THEN
            RAISE EXCEPTION 'marks exist for this paper' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_exam_paper';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER exam_papers_guard BEFORE UPDATE ON exam_papers
          FOR EACH ROW EXECUTE FUNCTION app.guard_exam_paper();

        CREATE FUNCTION app.guard_exam_mark() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE st text; top numeric;
        BEGIN
          IF TG_OP = 'UPDATE' AND (NEW.sitting_id, NEW.paper_id, NEW.student_id, NEW.school_id)
               IS DISTINCT FROM (OLD.sitting_id, OLD.paper_id, OLD.student_id, OLD.school_id) THEN
            RAISE EXCEPTION 'a mark cannot move' USING ERRCODE = 'check_violation', CONSTRAINT = 'guard_exam_mark_moved';
          END IF;
          SELECT s.marks_status INTO st FROM exam_sittings s
            WHERE s.school_id = NEW.school_id AND s.id = NEW.sitting_id FOR SHARE;
          IF st IS NULL OR st NOT IN ('draft', 'reopened') THEN
            RAISE EXCEPTION 'marks register is locked' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_exam_mark_locked';
          END IF;
          SELECT p.max_marks INTO top FROM exam_papers p
            WHERE p.school_id = NEW.school_id AND p.id = NEW.paper_id FOR SHARE;
          IF NEW.marks > top THEN
            RAISE EXCEPTION 'marks above maximum' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_exam_mark_maximum';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER exam_marks_guard BEFORE INSERT OR UPDATE ON exam_marks
          FOR EACH ROW EXECUTE FUNCTION app.guard_exam_mark();

        CREATE FUNCTION app.guard_exam_sitting() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF (NEW.paper_id, NEW.section_id, NEW.school_id) IS DISTINCT FROM (OLD.paper_id, OLD.section_id, OLD.school_id) THEN
            RAISE EXCEPTION 'a sitting cannot move' USING ERRCODE = 'check_violation', CONSTRAINT = 'guard_exam_sitting';
          END IF;
          IF NEW.marks_status IS DISTINCT FROM OLD.marks_status AND (OLD.marks_status, NEW.marks_status) NOT IN (
            ('draft', 'submitted'), ('reopened', 'submitted'),
            ('submitted', 'under_review'), ('submitted', 'approved'), ('submitted', 'reopened'),
            ('under_review', 'approved'), ('under_review', 'reopened'),
            ('approved', 'published'), ('approved', 'reopened'), ('published', 'reopened')) THEN
            RAISE EXCEPTION 'invalid marks workflow step' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_marks_workflow';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER exam_sittings_guard BEFORE UPDATE ON exam_sittings
          FOR EACH ROW EXECUTE FUNCTION app.guard_exam_sitting();

        -- Publications only ever gain superseded_at, once.
        CREATE FUNCTION app.guard_result_publication() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.superseded_at IS NOT NULL OR
             (to_jsonb(NEW) - 'superseded_at') IS DISTINCT FROM (to_jsonb(OLD) - 'superseded_at') THEN
            RAISE EXCEPTION 'published results are immutable' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_result_publication';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER result_publications_guard BEFORE UPDATE ON result_publications
          FOR EACH ROW EXECUTE FUNCTION app.guard_result_publication();

        CREATE FUNCTION app.guard_report_card_run() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status IN ('published', 'superseded', 'discarded') AND NOT (
               OLD.status = 'published' AND NEW.status = 'superseded'
               AND (to_jsonb(NEW) - 'status' - 'updated_at') = (to_jsonb(OLD) - 'status' - 'updated_at')) THEN
            RAISE EXCEPTION 'published report cards are immutable' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_report_card_run';
          END IF;
          IF NEW.status = 'published' AND OLD.status <> 'in_review' THEN
            RAISE EXCEPTION 'report cards need a review first' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_report_card_run';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER report_card_runs_guard BEFORE UPDATE ON report_card_runs
          FOR EACH ROW EXECUTE FUNCTION app.guard_report_card_run();

        CREATE FUNCTION app.guard_report_card() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE st text;
        BEGIN
          SELECT r.status INTO st FROM report_card_runs r
            WHERE r.school_id = NEW.school_id AND r.id = NEW.run_id FOR SHARE;
          IF st IS NULL OR st NOT IN ('draft', 'in_review') THEN
            RAISE EXCEPTION 'published report cards are immutable' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_report_card';
          END IF;
          IF TG_OP = 'UPDATE' AND (NEW.data, NEW.student_id, NEW.run_id) IS DISTINCT FROM
               (OLD.data, OLD.student_id, OLD.run_id) THEN
            RAISE EXCEPTION 'report card figures are immutable' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_report_card';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER report_cards_guard BEFORE INSERT OR UPDATE ON report_cards
          FOR EACH ROW EXECUTE FUNCTION app.guard_report_card();
        """
    )

    # ---- row-level security + grants --------------------------------------------------------------
    for table in TABLES:
        _sql(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY tenant_isolation ON {table}
              USING (school_id = app.current_school_id())
              WITH CHECK (school_id = app.current_school_id());
            """
        )
    # The worker finds which schools have due jobs; payloads hold ids only. It then does the
    # work inside an ordinary tenant transaction.
    _sql(
        """
        CREATE POLICY worker_discovery ON background_jobs FOR SELECT USING (app.scope() = 'platform');
        CREATE POLICY only_drafts_deleted ON assignments AS RESTRICTIVE FOR DELETE USING (status = 'draft');
        CREATE POLICY only_finished_deleted ON background_jobs AS RESTRICTIVE FOR DELETE
          USING (status = 'done');
        """
    )
    mutable = ", ".join(t for t in TABLES if t not in APPEND_ONLY)
    _sql(
        f"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            GRANT SELECT, INSERT, UPDATE ON {mutable} TO {APP_ROLE};
            GRANT SELECT, INSERT ON {", ".join(APPEND_ONLY)} TO {APP_ROLE};
            GRANT DELETE ON {", ".join(DELETABLE)} TO {APP_ROLE};
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    _sql(
        f"""
        DROP TABLE IF EXISTS {", ".join(reversed(TABLES))};
        DROP FUNCTION IF EXISTS app.guard_exam_paper();
        DROP FUNCTION IF EXISTS app.guard_exam_mark();
        DROP FUNCTION IF EXISTS app.guard_exam_sitting();
        DROP FUNCTION IF EXISTS app.guard_result_publication();
        DROP FUNCTION IF EXISTS app.guard_report_card_run();
        DROP FUNCTION IF EXISTS app.guard_report_card();
        ALTER TABLE sections DROP CONSTRAINT uq_sections_school_year_class_id;
        ALTER TABLE terms DROP CONSTRAINT uq_terms_school_year_id;
        """
    )
