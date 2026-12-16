-- Phase 1: Row Level Security. Users only see and touch their own data.
-- Run after 001_schema.sql.

alter table public.profiles enable row level security;
alter table public.verification_jobs enable row level security;
alter table public.extracted_objects enable row level security;
alter table public.comparison_results enable row level security;
alter table public.detected_errors enable row level security;
alter table public.verification_reports enable row level security;

-- profiles: a user manages only their own profile
create policy "profiles_select_own" on public.profiles
    for select using (auth.uid() = id);
create policy "profiles_update_own" on public.profiles
    for update using (auth.uid() = id) with check (auth.uid() = id);

-- verification_jobs: owner-only access. Deletion is explicit (no cascading silent deletes from clients).
create policy "jobs_select_own" on public.verification_jobs
    for select using (auth.uid() = user_id);
create policy "jobs_insert_own" on public.verification_jobs
    for insert with check (auth.uid() = user_id);
create policy "jobs_update_own" on public.verification_jobs
    for update using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "jobs_delete_own" on public.verification_jobs
    for delete using (auth.uid() = user_id);

-- Child tables: access follows the parent job's owner.
create policy "objects_owner_all" on public.extracted_objects
    for all using (
        exists (select 1 from public.verification_jobs j
                where j.id = extracted_objects.verification_id and j.user_id = auth.uid())
    ) with check (
        exists (select 1 from public.verification_jobs j
                where j.id = extracted_objects.verification_id and j.user_id = auth.uid())
    );

create policy "comparisons_owner_all" on public.comparison_results
    for all using (
        exists (select 1 from public.verification_jobs j
                where j.id = comparison_results.verification_id and j.user_id = auth.uid())
    ) with check (
        exists (select 1 from public.verification_jobs j
                where j.id = comparison_results.verification_id and j.user_id = auth.uid())
    );

create policy "errors_owner_all" on public.detected_errors
    for all using (
        exists (select 1 from public.verification_jobs j
                where j.id = detected_errors.verification_id and j.user_id = auth.uid())
    ) with check (
        exists (select 1 from public.verification_jobs j
                where j.id = detected_errors.verification_id and j.user_id = auth.uid())
    );

create policy "reports_owner_all" on public.verification_reports
    for all using (
        exists (select 1 from public.verification_jobs j
                where j.id = verification_reports.verification_id and j.user_id = auth.uid())
    ) with check (
        exists (select 1 from public.verification_jobs j
                where j.id = verification_reports.verification_id and j.user_id = auth.uid())
    );

-- Storage: source files live in a private bucket; paths start with the owner's user id.
-- Create the buckets as private in the dashboard (source-documents, reports), then:
create policy "source_docs_owner_read" on storage.objects
    for select using (
        bucket_id = 'source-documents'
        and (storage.foldername(name))[1] = auth.uid()::text
    );
create policy "source_docs_owner_insert" on storage.objects
    for insert with check (
        bucket_id = 'source-documents'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

create policy "reports_owner_read" on storage.objects
    for select using (
        bucket_id = 'reports'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

-- No UPDATE or DELETE policy on source-documents: source files are never modified by clients.
-- The backend uses only the anon key and the signed-in user's own token. It never uses a service role key.
