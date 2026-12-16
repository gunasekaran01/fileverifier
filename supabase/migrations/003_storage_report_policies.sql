-- Phase 8: let the backend, acting as the signed-in user, save report files.
-- Run after 002_rls_policies.sql.
-- Only the owner's own folder (first path segment = their user id) can be written.

create policy "reports_owner_insert" on storage.objects
    for insert with check (
        bucket_id = 'reports'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

-- Job rows and child rows already allow owner-only inserts and updates (see 002).
-- Source files remain insert-only: there is still no UPDATE or DELETE policy on source-documents.
