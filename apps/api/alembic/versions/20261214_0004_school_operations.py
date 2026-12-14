"""M2 school operations: configuration, academic structure, students, staff, timetable,
attendance (manual + QR), leave and CSV import.

Every table here is tenant-owned: ENABLE + FORCE row-level security with the standard
`tenant_isolation` policy, so the non-owner runtime role sees only the school bound to the
transaction. Cross-table references use composite (school_id, …) foreign keys so a row can
never point at another school's data, even through a bug in application code.

History is preserved by design: nothing here is deleted by the application (DELETE is not
granted) except draft timetable slots; status events and attendance corrections are
append-only (SELECT/INSERT only); a published timetable version is immutable (trigger).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-14
"""

import re
from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "schoolos_app"

TABLES = (
    "school_settings",
    "academic_years",
    "terms",
    "calendar_events",
    "rooms",
    "subjects",
    "classes",
    "sections",
    "class_subjects",
    "staff_profiles",
    "teaching_assignments",
    "student_photos",
    "student_status_events",
    "enrollments",
    "periods",
    "timetable_versions",
    "timetable_slots",
    "attendance_sessions",
    "attendance_records",
    "attendance_corrections",
    "leave_requests",
    "import_batches",
)
APPEND_ONLY = ("student_status_events", "attendance_corrections")

TS = """
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
"""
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
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    # ---- A. school configuration ------------------------------------------------------------
    _sql(
        f"""
        ALTER TABLE schools
          ADD COLUMN website varchar(200),
          ADD COLUMN principal_name varchar(120),
          ADD COLUMN affiliation_number varchar(40),
          ADD COLUMN established_year smallint
            CONSTRAINT ck_schools_established_year_valid
            CHECK (established_year IS NULL OR established_year BETWEEN 1800 AND 2200);

        CREATE TABLE school_settings (
          school_id uuid NOT NULL PRIMARY KEY REFERENCES schools (id) ON DELETE RESTRICT,
          working_days smallint[] NOT NULL DEFAULT '{{1,2,3,4,5,6}}',
          day_starts_at time NOT NULL DEFAULT '09:00',
          day_ends_at time NOT NULL DEFAULT '16:00',
          attendance_mode varchar(10) NOT NULL DEFAULT 'daily',
          late_after_minutes smallint NOT NULL DEFAULT 10,
          min_attendance_percent smallint NOT NULL DEFAULT 75,
          admission_auto boolean NOT NULL DEFAULT true,
          admission_prefix varchar(20) NOT NULL DEFAULT '',
          admission_next_number integer NOT NULL DEFAULT 1,
          admission_padding smallint NOT NULL DEFAULT 4,
          employee_prefix varchar(20) NOT NULL DEFAULT 'EMP',
          employee_next_number integer NOT NULL DEFAULT 1,
          qr_token_seconds smallint NOT NULL DEFAULT 30,
          qr_session_minutes smallint NOT NULL DEFAULT 15,
          class_teacher_approves_leave boolean NOT NULL DEFAULT true,
          updated_by uuid,
          {TS},
          CONSTRAINT ck_school_settings_working_days_valid CHECK (
            cardinality(working_days) BETWEEN 1 AND 7 AND working_days <@ '{{1,2,3,4,5,6,7}}'::smallint[]),
          CONSTRAINT ck_school_settings_day_valid CHECK (day_ends_at > day_starts_at),
          CONSTRAINT ck_school_settings_mode_valid CHECK (attendance_mode IN ('daily', 'period')),
          CONSTRAINT ck_school_settings_late_valid CHECK (late_after_minutes BETWEEN 0 AND 240),
          CONSTRAINT ck_school_settings_min_pct_valid CHECK (min_attendance_percent BETWEEN 0 AND 100),
          CONSTRAINT ck_school_settings_admission_valid CHECK (
            admission_next_number >= 1 AND admission_padding BETWEEN 1 AND 10
            AND admission_prefix ~ '^[A-Za-z0-9/_.-]*$'),
          CONSTRAINT ck_school_settings_employee_valid CHECK (
            employee_next_number >= 1 AND employee_prefix ~ '^[A-Za-z0-9/_.-]*$'),
          CONSTRAINT ck_school_settings_qr_valid CHECK (
            qr_token_seconds BETWEEN 10 AND 120 AND qr_session_minutes BETWEEN 1 AND 120)
        );

        CREATE TABLE academic_years (
          {ID}, {SCHOOL},
          name varchar(40) NOT NULL,
          starts_on date NOT NULL,
          ends_on date NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'planned',
          closed_at timestamptz,
          created_by uuid,
          {TS},
          CONSTRAINT uq_academic_years_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_academic_years_school_id_name UNIQUE (school_id, name),
          CONSTRAINT ck_academic_years_range_valid CHECK (ends_on > starts_on
            AND ends_on - starts_on <= 550),
          CONSTRAINT ck_academic_years_status_valid CHECK (status IN ('planned', 'active', 'closed')),
          CONSTRAINT ex_academic_years_no_overlap EXCLUDE USING gist (
            school_id WITH =, daterange(starts_on, ends_on, '[]') WITH &&)
        );
        CREATE UNIQUE INDEX uq_academic_years_one_active ON academic_years (school_id)
          WHERE status = 'active';

        CREATE TABLE terms (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          name varchar(40) NOT NULL,
          starts_on date NOT NULL,
          ends_on date NOT NULL,
          {TS},
          CONSTRAINT fk_terms_academic_year FOREIGN KEY (school_id, academic_year_id)
            REFERENCES academic_years (school_id, id),
          CONSTRAINT uq_terms_year_name UNIQUE (school_id, academic_year_id, name),
          CONSTRAINT ck_terms_range_valid CHECK (ends_on >= starts_on),
          CONSTRAINT ex_terms_no_overlap EXCLUDE USING gist (
            school_id WITH =, academic_year_id WITH =, daterange(starts_on, ends_on, '[]') WITH &&)
        );

        CREATE TABLE calendar_events (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          title varchar(120) NOT NULL,
          kind varchar(12) NOT NULL,
          starts_on date NOT NULL,
          ends_on date NOT NULL,
          notes text,
          status varchar(10) NOT NULL DEFAULT 'active',
          created_by uuid,
          {TS},
          CONSTRAINT fk_calendar_events_academic_year FOREIGN KEY (school_id, academic_year_id)
            REFERENCES academic_years (school_id, id),
          CONSTRAINT ck_calendar_events_kind_valid CHECK (kind IN ('holiday', 'vacation', 'exam', 'event')),
          CONSTRAINT ck_calendar_events_status_valid CHECK (status IN ('active', 'cancelled')),
          CONSTRAINT ck_calendar_events_range_valid CHECK (ends_on >= starts_on)
        );
        CREATE INDEX ix_calendar_events_range ON calendar_events (school_id, starts_on, ends_on);
        """
    )

    # ---- B. academic structure ----------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE rooms (
          {ID}, {SCHOOL},
          name varchar(60) NOT NULL,
          capacity smallint CHECK (capacity IS NULL OR capacity BETWEEN 1 AND 2000),
          status varchar(10) NOT NULL DEFAULT 'active',
          {TS},
          CONSTRAINT uq_rooms_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_rooms_school_id_name UNIQUE (school_id, name),
          CONSTRAINT ck_rooms_status_valid CHECK (status IN ('active', 'inactive'))
        );

        CREATE TABLE subjects (
          {ID}, {SCHOOL},
          code varchar(20) NOT NULL,
          name varchar(80) NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'active',
          {TS},
          CONSTRAINT uq_subjects_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_subjects_school_id_code UNIQUE (school_id, code),
          CONSTRAINT ck_subjects_status_valid CHECK (status IN ('active', 'inactive'))
        );

        CREATE TABLE classes (
          {ID}, {SCHOOL},
          name varchar(40) NOT NULL,
          sort_order smallint NOT NULL DEFAULT 0,
          status varchar(10) NOT NULL DEFAULT 'active',
          {TS},
          CONSTRAINT uq_classes_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_classes_school_id_name UNIQUE (school_id, name),
          CONSTRAINT ck_classes_status_valid CHECK (status IN ('active', 'inactive'))
        );

        CREATE TABLE sections (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          class_id uuid NOT NULL,
          name varchar(20) NOT NULL,
          room_id uuid,
          capacity smallint CHECK (capacity IS NULL OR capacity BETWEEN 1 AND 500),
          class_teacher_membership_id uuid,
          class_teacher_role varchar(20) NOT NULL DEFAULT 'teacher',
          status varchar(10) NOT NULL DEFAULT 'active',
          {TS},
          CONSTRAINT uq_sections_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_sections_school_year_id UNIQUE (school_id, academic_year_id, id),
          CONSTRAINT uq_sections_year_class_name UNIQUE (school_id, academic_year_id, class_id, name),
          CONSTRAINT fk_sections_academic_year FOREIGN KEY (school_id, academic_year_id)
            REFERENCES academic_years (school_id, id),
          CONSTRAINT fk_sections_class FOREIGN KEY (school_id, class_id) REFERENCES classes (school_id, id),
          CONSTRAINT fk_sections_room FOREIGN KEY (school_id, room_id) REFERENCES rooms (school_id, id),
          CONSTRAINT fk_sections_class_teacher FOREIGN KEY (school_id, class_teacher_membership_id, class_teacher_role)
            REFERENCES memberships (school_id, id, role),
          CONSTRAINT ck_sections_class_teacher_role CHECK (class_teacher_role = 'teacher'),
          CONSTRAINT ck_sections_status_valid CHECK (status IN ('active', 'inactive'))
        );
        CREATE INDEX ix_sections_class_teacher ON sections (school_id, class_teacher_membership_id);

        CREATE TABLE class_subjects (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          class_id uuid NOT NULL,
          subject_id uuid NOT NULL,
          periods_per_week smallint CHECK (periods_per_week IS NULL OR periods_per_week BETWEEN 0 AND 60),
          status varchar(10) NOT NULL DEFAULT 'active',
          {TS},
          CONSTRAINT uq_class_subjects_link UNIQUE (school_id, academic_year_id, class_id, subject_id),
          CONSTRAINT fk_class_subjects_academic_year FOREIGN KEY (school_id, academic_year_id)
            REFERENCES academic_years (school_id, id),
          CONSTRAINT fk_class_subjects_class FOREIGN KEY (school_id, class_id) REFERENCES classes (school_id, id),
          CONSTRAINT fk_class_subjects_subject FOREIGN KEY (school_id, subject_id) REFERENCES subjects (school_id, id),
          CONSTRAINT ck_class_subjects_status_valid CHECK (status IN ('active', 'inactive'))
        );
        """
    )

    # ---- D. staff ------------------------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE staff_profiles (
          {ID}, {SCHOOL},
          membership_id uuid NOT NULL,
          membership_role varchar(20) NOT NULL,
          employee_id varchar(30),
          designation varchar(80),
          department varchar(80),
          work_phone varchar(16),
          joined_on date,
          left_on date,
          employment_status varchar(10) NOT NULL DEFAULT 'active',
          qualifications text,
          notes text,
          updated_by uuid,
          {TS},
          CONSTRAINT uq_staff_profiles_membership UNIQUE (school_id, membership_id),
          CONSTRAINT fk_staff_profiles_membership FOREIGN KEY (school_id, membership_id, membership_role)
            REFERENCES memberships (school_id, id, role),
          CONSTRAINT ck_staff_profiles_role_valid CHECK (membership_role IN ('school_admin', 'teacher')),
          CONSTRAINT ck_staff_profiles_status_valid CHECK (
            employment_status IN ('active', 'on_leave', 'inactive', 'left')),
          CONSTRAINT ck_staff_profiles_dates_valid CHECK (left_on IS NULL OR joined_on IS NULL OR left_on >= joined_on)
        );
        CREATE UNIQUE INDEX uq_staff_profiles_employee_id ON staff_profiles (school_id, lower(employee_id))
          WHERE employee_id IS NOT NULL;

        CREATE TABLE teaching_assignments (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          section_id uuid NOT NULL,
          subject_id uuid NOT NULL,
          teacher_membership_id uuid NOT NULL,
          teacher_role varchar(20) NOT NULL DEFAULT 'teacher',
          status varchar(10) NOT NULL DEFAULT 'active',
          starts_on date NOT NULL DEFAULT CURRENT_DATE,
          ended_on date,
          created_by uuid,
          ended_by uuid,
          {TS},
          CONSTRAINT fk_teaching_assignments_section FOREIGN KEY (school_id, academic_year_id, section_id)
            REFERENCES sections (school_id, academic_year_id, id),
          CONSTRAINT fk_teaching_assignments_subject FOREIGN KEY (school_id, subject_id)
            REFERENCES subjects (school_id, id),
          CONSTRAINT fk_teaching_assignments_teacher FOREIGN KEY (school_id, teacher_membership_id, teacher_role)
            REFERENCES memberships (school_id, id, role),
          CONSTRAINT ck_teaching_assignments_role CHECK (teacher_role = 'teacher'),
          CONSTRAINT ck_teaching_assignments_status_valid CHECK (status IN ('active', 'ended')),
          CONSTRAINT ck_teaching_assignments_ended CHECK ((status = 'ended') = (ended_on IS NOT NULL))
        );
        CREATE UNIQUE INDEX uq_teaching_assignments_active ON teaching_assignments (school_id, section_id, subject_id)
          WHERE status = 'active';
        CREATE INDEX ix_teaching_assignments_teacher ON teaching_assignments (school_id, teacher_membership_id, status);
        """
    )

    # ---- C. students -------------------------------------------------------------------------
    _sql(
        f"""
        ALTER TABLE students DROP CONSTRAINT ck_students_status_valid;
        ALTER TABLE students ALTER COLUMN status TYPE varchar(12);
        ALTER TABLE students
          ADD COLUMN date_of_birth date,
          ADD COLUMN gender varchar(12),
          ADD COLUMN admission_date date,
          ADD COLUMN address text,
          ADD COLUMN blood_group varchar(5),
          ADD COLUMN previous_school varchar(200),
          ADD COLUMN notes text,
          ADD COLUMN status_changed_at timestamptz,
          ADD COLUMN updated_by uuid,
          ADD CONSTRAINT ck_students_status_valid CHECK (
            status IN ('active', 'inactive', 'transferred', 'withdrawn', 'graduated')),
          ADD CONSTRAINT ck_students_gender_valid CHECK (
            gender IS NULL OR gender IN ('female', 'male', 'other', 'undisclosed')),
          ADD CONSTRAINT ck_students_blood_group_valid CHECK (
            blood_group IS NULL OR blood_group IN ('A+','A-','B+','B-','AB+','AB-','O+','O-'));
        CREATE INDEX ix_students_name ON students (school_id, lower(full_name));

        CREATE TABLE student_photos (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          content_type varchar(20) NOT NULL,
          data bytea NOT NULL,
          byte_size integer NOT NULL,
          sha256 varchar(64) NOT NULL,
          uploaded_by uuid,
          {TS},
          CONSTRAINT uq_student_photos_student UNIQUE (school_id, student_id),
          CONSTRAINT fk_student_photos_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT ck_student_photos_type_valid CHECK (content_type IN ('image/jpeg', 'image/png', 'image/webp')),
          CONSTRAINT ck_student_photos_size_valid CHECK (byte_size BETWEEN 1 AND 524288 AND octet_length(data) = byte_size)
        );

        CREATE TABLE student_status_events (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          event varchar(20) NOT NULL,
          from_status varchar(12),
          to_status varchar(12),
          effective_on date NOT NULL,
          reason text,
          details jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          actor_user_id uuid,
          created_at timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT fk_student_status_events_student FOREIGN KEY (school_id, student_id)
            REFERENCES students (school_id, id),
          CONSTRAINT ck_student_status_events_event_valid CHECK (event IN (
            'admitted', 'enrolled', 'section_changed', 'promoted', 'detained', 'transferred',
            'withdrawn', 'graduated', 'deactivated', 'reactivated', 'imported'))
        );
        CREATE INDEX ix_student_status_events_student ON student_status_events (school_id, student_id, created_at);

        CREATE TABLE enrollments (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          academic_year_id uuid NOT NULL,
          section_id uuid NOT NULL,
          roll_number integer CHECK (roll_number IS NULL OR roll_number BETWEEN 1 AND 9999),
          status varchar(10) NOT NULL DEFAULT 'active',
          end_reason varchar(20),
          enrolled_on date NOT NULL DEFAULT CURRENT_DATE,
          ended_on date,
          created_by uuid,
          ended_by uuid,
          {TS},
          CONSTRAINT fk_enrollments_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT fk_enrollments_section FOREIGN KEY (school_id, academic_year_id, section_id)
            REFERENCES sections (school_id, academic_year_id, id),
          CONSTRAINT ck_enrollments_status_valid CHECK (status IN ('active', 'ended')),
          CONSTRAINT ck_enrollments_end_valid CHECK (
            (status = 'active' AND ended_on IS NULL AND end_reason IS NULL)
            OR (status = 'ended' AND ended_on IS NOT NULL AND end_reason IN (
              'promoted', 'detained', 'section_changed', 'transferred', 'withdrawn', 'graduated',
              'year_closed', 'deactivated')))
        );
        CREATE UNIQUE INDEX uq_enrollments_active_per_year ON enrollments (school_id, student_id, academic_year_id)
          WHERE status = 'active';
        CREATE UNIQUE INDEX uq_enrollments_roll ON enrollments (school_id, section_id, roll_number)
          WHERE status = 'active' AND roll_number IS NOT NULL;
        CREATE INDEX ix_enrollments_section ON enrollments (school_id, section_id, status);
        """
    )

    # ---- F. timetable --------------------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE periods (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          sequence smallint NOT NULL CHECK (sequence BETWEEN 1 AND 30),
          name varchar(40) NOT NULL,
          starts_at time NOT NULL,
          ends_at time NOT NULL,
          kind varchar(10) NOT NULL DEFAULT 'lesson',
          {TS},
          CONSTRAINT uq_periods_school_year_id UNIQUE (school_id, academic_year_id, id),
          CONSTRAINT uq_periods_sequence UNIQUE (school_id, academic_year_id, sequence),
          CONSTRAINT fk_periods_academic_year FOREIGN KEY (school_id, academic_year_id)
            REFERENCES academic_years (school_id, id),
          CONSTRAINT ck_periods_time_valid CHECK (ends_at > starts_at),
          CONSTRAINT ck_periods_kind_valid CHECK (kind IN ('lesson', 'break', 'assembly'))
        );

        CREATE TABLE timetable_versions (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          name varchar(80) NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'draft',
          effective_from date,
          based_on_version_id uuid,
          notes text,
          created_by uuid,
          published_by uuid,
          published_at timestamptz,
          archived_at timestamptz,
          {TS},
          CONSTRAINT uq_timetable_versions_school_year_id UNIQUE (school_id, academic_year_id, id),
          CONSTRAINT fk_timetable_versions_academic_year FOREIGN KEY (school_id, academic_year_id)
            REFERENCES academic_years (school_id, id),
          CONSTRAINT ck_timetable_versions_status_valid CHECK (status IN ('draft', 'published', 'archived')),
          CONSTRAINT ck_timetable_versions_published CHECK (
            status = 'draft' OR (published_at IS NOT NULL AND published_by IS NOT NULL))
        );
        CREATE UNIQUE INDEX uq_timetable_versions_one_published ON timetable_versions (school_id, academic_year_id)
          WHERE status = 'published';

        CREATE TABLE timetable_slots (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          version_id uuid NOT NULL,
          weekday smallint NOT NULL CHECK (weekday BETWEEN 1 AND 7),
          period_id uuid NOT NULL,
          section_id uuid NOT NULL,
          subject_id uuid NOT NULL,
          teacher_membership_id uuid NOT NULL,
          teacher_role varchar(20) NOT NULL DEFAULT 'teacher',
          room_id uuid,
          created_by uuid,
          {TS},
          CONSTRAINT fk_timetable_slots_version FOREIGN KEY (school_id, academic_year_id, version_id)
            REFERENCES timetable_versions (school_id, academic_year_id, id),
          CONSTRAINT fk_timetable_slots_period FOREIGN KEY (school_id, academic_year_id, period_id)
            REFERENCES periods (school_id, academic_year_id, id),
          CONSTRAINT fk_timetable_slots_section FOREIGN KEY (school_id, academic_year_id, section_id)
            REFERENCES sections (school_id, academic_year_id, id),
          CONSTRAINT fk_timetable_slots_subject FOREIGN KEY (school_id, subject_id) REFERENCES subjects (school_id, id),
          CONSTRAINT fk_timetable_slots_teacher FOREIGN KEY (school_id, teacher_membership_id, teacher_role)
            REFERENCES memberships (school_id, id, role),
          CONSTRAINT fk_timetable_slots_room FOREIGN KEY (school_id, room_id) REFERENCES rooms (school_id, id),
          CONSTRAINT ck_timetable_slots_role CHECK (teacher_role = 'teacher'),
          -- Conflict rules, enforced by the database so concurrent edits cannot double-book:
          CONSTRAINT uq_timetable_slots_section_busy UNIQUE (school_id, version_id, weekday, period_id, section_id),
          CONSTRAINT uq_timetable_slots_teacher_busy UNIQUE (school_id, version_id, weekday, period_id, teacher_membership_id)
        );
        CREATE UNIQUE INDEX uq_timetable_slots_room_busy ON timetable_slots (school_id, version_id, weekday, period_id, room_id)
          WHERE room_id IS NOT NULL;
        CREATE INDEX ix_timetable_slots_teacher ON timetable_slots (school_id, teacher_membership_id);

        -- A published or archived version is history: its slots can no longer change.
        CREATE OR REPLACE FUNCTION app.guard_timetable_slot() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE v_status text;
        BEGIN
          SELECT status INTO v_status FROM timetable_versions
           WHERE id = COALESCE(NEW.version_id, OLD.version_id);
          IF v_status IS DISTINCT FROM 'draft' THEN
            RAISE EXCEPTION 'timetable version is not a draft' USING ERRCODE = '42501';
          END IF;
          IF TG_OP = 'UPDATE' AND NEW.version_id <> OLD.version_id THEN
            RAISE EXCEPTION 'slot version is immutable' USING ERRCODE = '42501';
          END IF;
          RETURN COALESCE(NEW, OLD);
        END $$;
        CREATE TRIGGER timetable_slots_guard BEFORE INSERT OR UPDATE OR DELETE ON timetable_slots
          FOR EACH ROW EXECUTE FUNCTION app.guard_timetable_slot();
        """
    )

    # ---- G. attendance -----------------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE attendance_sessions (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          section_id uuid NOT NULL,
          session_date date NOT NULL,
          period_id uuid,
          subject_id uuid,
          mode varchar(10) NOT NULL DEFAULT 'manual',
          status varchar(10) NOT NULL DEFAULT 'open',
          opened_by_user_id uuid NOT NULL,
          opened_by_membership_id uuid,
          opened_at timestamptz NOT NULL DEFAULT now(),
          closed_by_user_id uuid,
          closed_at timestamptz,
          qr_nonce varchar(64),
          qr_expires_at timestamptz,
          {TS},
          CONSTRAINT uq_attendance_sessions_school_id_id UNIQUE (school_id, id),
          CONSTRAINT fk_attendance_sessions_section FOREIGN KEY (school_id, academic_year_id, section_id)
            REFERENCES sections (school_id, academic_year_id, id),
          CONSTRAINT fk_attendance_sessions_period FOREIGN KEY (school_id, academic_year_id, period_id)
            REFERENCES periods (school_id, academic_year_id, id),
          CONSTRAINT fk_attendance_sessions_subject FOREIGN KEY (school_id, subject_id)
            REFERENCES subjects (school_id, id),
          CONSTRAINT ck_attendance_sessions_mode_valid CHECK (mode IN ('manual', 'qr')),
          CONSTRAINT ck_attendance_sessions_status_valid CHECK (status IN ('open', 'closed')),
          CONSTRAINT ck_attendance_sessions_closed CHECK (
            (status = 'closed') = (closed_at IS NOT NULL AND closed_by_user_id IS NOT NULL)),
          CONSTRAINT ck_attendance_sessions_qr CHECK (
            mode = 'manual' OR (qr_nonce IS NOT NULL AND qr_expires_at IS NOT NULL))
        );
        CREATE UNIQUE INDEX uq_attendance_sessions_daily ON attendance_sessions (school_id, section_id, session_date)
          WHERE period_id IS NULL;
        CREATE UNIQUE INDEX uq_attendance_sessions_period
          ON attendance_sessions (school_id, section_id, session_date, period_id) WHERE period_id IS NOT NULL;
        CREATE INDEX ix_attendance_sessions_date ON attendance_sessions (school_id, session_date);

        CREATE TABLE attendance_records (
          {ID}, {SCHOOL},
          session_id uuid NOT NULL,
          student_id uuid NOT NULL,
          status varchar(10) NOT NULL,
          source varchar(20) NOT NULL DEFAULT 'manual',
          note varchar(300),
          marked_by_user_id uuid NOT NULL,
          marked_at timestamptz NOT NULL DEFAULT now(),
          check_in_ip inet,
          revision integer NOT NULL DEFAULT 1,
          {TS},
          CONSTRAINT uq_attendance_records_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_attendance_records_once UNIQUE (school_id, session_id, student_id),
          CONSTRAINT fk_attendance_records_session FOREIGN KEY (school_id, session_id)
            REFERENCES attendance_sessions (school_id, id),
          CONSTRAINT fk_attendance_records_student FOREIGN KEY (school_id, student_id)
            REFERENCES students (school_id, id),
          CONSTRAINT ck_attendance_records_status_valid CHECK (status IN ('present', 'absent', 'late', 'excused')),
          CONSTRAINT ck_attendance_records_source_valid CHECK (
            source IN ('manual', 'qr', 'teacher_assisted', 'leave', 'auto_absent', 'correction'))
        );
        CREATE INDEX ix_attendance_records_student ON attendance_records (school_id, student_id);

        CREATE TABLE attendance_corrections (
          {ID}, {SCHOOL},
          record_id uuid NOT NULL,
          session_id uuid NOT NULL,
          student_id uuid NOT NULL,
          from_status varchar(10) NOT NULL,
          to_status varchar(10) NOT NULL,
          reason text NOT NULL CHECK (length(btrim(reason)) >= 3),
          corrected_by_user_id uuid NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT fk_attendance_corrections_record FOREIGN KEY (school_id, record_id)
            REFERENCES attendance_records (school_id, id),
          CONSTRAINT ck_attendance_corrections_changed CHECK (from_status <> to_status)
        );
        CREATE INDEX ix_attendance_corrections_record ON attendance_corrections (school_id, record_id);
        """
    )

    # ---- H. leave, import ---------------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE leave_requests (
          {ID}, {SCHOOL},
          subject_kind varchar(10) NOT NULL,
          student_id uuid,
          staff_membership_id uuid,
          category varchar(12) NOT NULL,
          starts_on date NOT NULL,
          ends_on date NOT NULL,
          reason text NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'pending',
          requested_by_user_id uuid NOT NULL,
          requested_by_membership_id uuid,
          decided_by_user_id uuid,
          decided_at timestamptz,
          decision_note text,
          cancelled_at timestamptz,
          {TS},
          CONSTRAINT fk_leave_requests_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT fk_leave_requests_staff FOREIGN KEY (school_id, staff_membership_id)
            REFERENCES memberships (school_id, id),
          CONSTRAINT ck_leave_requests_subject CHECK (
            (subject_kind = 'student' AND student_id IS NOT NULL AND staff_membership_id IS NULL)
            OR (subject_kind = 'staff' AND staff_membership_id IS NOT NULL AND student_id IS NULL)),
          CONSTRAINT ck_leave_requests_category_valid CHECK (
            category IN ('sick', 'casual', 'family', 'medical', 'official', 'earned', 'other')),
          CONSTRAINT ck_leave_requests_range_valid CHECK (ends_on >= starts_on AND ends_on - starts_on <= 180),
          CONSTRAINT ck_leave_requests_status_valid CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
          CONSTRAINT ck_leave_requests_decided CHECK (
            status NOT IN ('approved', 'rejected') OR (decided_by_user_id IS NOT NULL AND decided_at IS NOT NULL)),
          CONSTRAINT ck_leave_requests_reason CHECK (length(btrim(reason)) >= 3)
        );
        CREATE INDEX ix_leave_requests_student ON leave_requests (school_id, student_id, starts_on);
        CREATE INDEX ix_leave_requests_staff ON leave_requests (school_id, staff_membership_id, starts_on);
        CREATE INDEX ix_leave_requests_status ON leave_requests (school_id, status);

        CREATE TABLE import_batches (
          {ID}, {SCHOOL},
          kind varchar(20) NOT NULL DEFAULT 'students',
          status varchar(10) NOT NULL DEFAULT 'previewed',
          file_name varchar(200),
          academic_year_id uuid,
          total_rows integer NOT NULL DEFAULT 0,
          valid_rows integer NOT NULL DEFAULT 0,
          error_rows integer NOT NULL DEFAULT 0,
          rows jsonb,
          errors jsonb NOT NULL DEFAULT '[]'::jsonb,
          summary jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          created_by uuid NOT NULL,
          committed_by uuid,
          committed_at timestamptz,
          expires_at timestamptz NOT NULL,
          {TS},
          CONSTRAINT fk_import_batches_academic_year FOREIGN KEY (school_id, academic_year_id)
            REFERENCES academic_years (school_id, id),
          CONSTRAINT ck_import_batches_kind_valid CHECK (kind IN ('students')),
          CONSTRAINT ck_import_batches_status_valid CHECK (status IN ('previewed', 'committed', 'discarded'))
        );
        """
    )

    # ---- row-level security + grants -----------------------------------------------------------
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
    mutable = ", ".join(t for t in TABLES if t not in APPEND_ONLY)
    append_only = ", ".join(APPEND_ONLY)
    _sql(
        f"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            GRANT SELECT, INSERT, UPDATE ON {mutable} TO {APP_ROLE};
            GRANT SELECT, INSERT ON {append_only} TO {APP_ROLE};
            GRANT DELETE ON timetable_slots TO {APP_ROLE};
            GRANT EXECUTE ON FUNCTION app.guard_timetable_slot() TO {APP_ROLE};
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    _sql(
        """
        DROP TABLE IF EXISTS import_batches, leave_requests, attendance_corrections, attendance_records,
          attendance_sessions, timetable_slots, timetable_versions, periods, enrollments,
          student_status_events, student_photos, teaching_assignments, staff_profiles, class_subjects,
          sections, classes, subjects, rooms, calendar_events, terms, academic_years, school_settings;
        DROP FUNCTION IF EXISTS app.guard_timetable_slot();
        DROP INDEX IF EXISTS ix_students_name;
        ALTER TABLE students DROP CONSTRAINT ck_students_status_valid,
          DROP CONSTRAINT ck_students_gender_valid, DROP CONSTRAINT ck_students_blood_group_valid;
        ALTER TABLE students NO FORCE ROW LEVEL SECURITY;
        UPDATE students SET status = 'inactive' WHERE status NOT IN ('active', 'inactive');
        ALTER TABLE students FORCE ROW LEVEL SECURITY;
        ALTER TABLE students
          DROP COLUMN date_of_birth, DROP COLUMN gender, DROP COLUMN admission_date, DROP COLUMN address,
          DROP COLUMN blood_group, DROP COLUMN previous_school, DROP COLUMN notes,
          DROP COLUMN status_changed_at, DROP COLUMN updated_by,
          ALTER COLUMN status TYPE varchar(10),
          ADD CONSTRAINT ck_students_status_valid CHECK (status IN ('active', 'inactive'));
        ALTER TABLE schools DROP COLUMN website, DROP COLUMN principal_name,
          DROP COLUMN affiliation_number, DROP COLUMN established_year;
        """
    )
