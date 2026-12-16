-- Phase 8 setup fix: table privileges and storage buckets.
-- Run after 003_storage_report_policies.sql. Safe to run more than once.

-- 1. Privileges. Row-level security (002) still decides which rows each user sees;
--    these grants only let the signed-in role reach the tables at all.
grant usage on schema public to authenticated;
grant select, insert, update, delete on
    public.profiles,
    public.verification_jobs,
    public.extracted_objects,
    public.comparison_results,
    public.detected_errors,
    public.verification_reports
to authenticated;

-- 2. Storage buckets. Created private, so files are only reachable through the policies in 002 and 003.
insert into storage.buckets (id, name, public)
values
    ('source-documents', 'source-documents', false),
    ('reports', 'reports', false)
on conflict (id) do nothing;
