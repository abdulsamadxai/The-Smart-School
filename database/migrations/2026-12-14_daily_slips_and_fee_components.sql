-- The Smart School: create the missing daily_slips table and the fee
-- breakdown columns used to prevent arrears being counted twice.
-- Safe to run more than once in the Supabase SQL Editor.
-- This only adds a table/columns/indexes; it does not delete or change
-- existing student or fee rows.

CREATE TABLE IF NOT EXISTS public.daily_slips (
    id SERIAL PRIMARY KEY,
    slip_date VARCHAR NOT NULL,
    payment_method VARCHAR NOT NULL,
    total_amount DOUBLE PRECISION NOT NULL DEFAULT 0,
    record_count INTEGER NOT NULL DEFAULT 0,
    printed_by VARCHAR,
    printed_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_daily_slip_date_method UNIQUE (slip_date, payment_method)
);

CREATE INDEX IF NOT EXISTS ix_daily_slips_slip_date
    ON public.daily_slips (slip_date);
CREATE INDEX IF NOT EXISTS ix_daily_slips_payment_method
    ON public.daily_slips (payment_method);

ALTER TABLE public.fee_records
    ADD COLUMN IF NOT EXISTS payment_method VARCHAR;
ALTER TABLE public.fee_records
    ADD COLUMN IF NOT EXISTS cleared_date VARCHAR;
ALTER TABLE public.fee_records
    ADD COLUMN IF NOT EXISTS invoice_id VARCHAR;
ALTER TABLE public.fee_records
    ADD COLUMN IF NOT EXISTS base_amount DOUBLE PRECISION NOT NULL DEFAULT 0;
ALTER TABLE public.fee_records
    ADD COLUMN IF NOT EXISTS arrears_amount DOUBLE PRECISION NOT NULL DEFAULT 0;
ALTER TABLE public.fee_records
    ADD COLUMN IF NOT EXISTS admission_amount DOUBLE PRECISION NOT NULL DEFAULT 0;

-- Older fee rows had no breakdown; their full amount is the base amount.
UPDATE public.fee_records
SET base_amount = amount_due
WHERE base_amount = 0
  AND arrears_amount = 0
  AND admission_amount = 0
  AND amount_due <> 0;

CREATE INDEX IF NOT EXISTS ix_fee_records_student_id
    ON public.fee_records (student_id);
CREATE INDEX IF NOT EXISTS ix_fee_records_fee_month
    ON public.fee_records (fee_month);
CREATE INDEX IF NOT EXISTS ix_fee_records_status
    ON public.fee_records (status);
CREATE INDEX IF NOT EXISTS ix_fee_records_cleared_date
    ON public.fee_records (cleared_date);
CREATE INDEX IF NOT EXISTS ix_history_logs_student_id
    ON public.history_logs (student_id);

-- Unique indexes. If one fails because duplicate legacy rows exist,
-- stop and clean those duplicates manually; do not delete fee records
-- blindly. NULL GR numbers are allowed more than once by Postgres.
CREATE UNIQUE INDEX IF NOT EXISTS uq_student_gr_number
    ON public.students (gr_number);
CREATE UNIQUE INDEX IF NOT EXISTS uq_fee_student_month
    ON public.fee_records (student_id, fee_month);
CREATE UNIQUE INDEX IF NOT EXISTS uq_criteria_class_name
    ON public.criteria_settings (class_name);
