-- Phase 1: Supabase PostgreSQL schema
-- Run in the Supabase SQL editor (or via supabase db push).

create extension if not exists "pgcrypto";

-- ---------- profiles ----------
create table if not exists public.profiles (
    id uuid primary key references auth.users (id) on delete cascade,
    full_name text,
    email text not null,
    created_at timestamptz not null default now()
);

-- ---------- verification_jobs ----------
create table if not exists public.verification_jobs (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.profiles (id) on delete cascade,
    original_docx_path text not null,
    typeset_pdf_path text not null,
    output_pdf_path text,
    original_docx_sha256 text not null,
    typeset_pdf_sha256 text not null,
    status text not null default 'uploaded'
        check (status in ('uploaded', 'queued', 'processing', 'completed', 'failed', 'cancelled')),
    total_pages integer,
    total_errors integer not null default 0,
    total_warnings integer not null default 0,
    error_message text,
    started_at timestamptz,
    completed_at timestamptz,
    created_at timestamptz not null default now()
);
create index if not exists idx_verification_jobs_user on public.verification_jobs (user_id, created_at desc);

-- ---------- extracted_objects ----------
create table if not exists public.extracted_objects (
    id uuid primary key default gen_random_uuid(),
    verification_id uuid not null references public.verification_jobs (id) on delete cascade,
    source_type text not null check (source_type in ('docx', 'pdf')),
    object_id text not null,
    object_type text not null,
    object_order integer not null,
    page_number integer,
    content text,
    metadata jsonb not null default '{}'::jsonb,
    coordinates jsonb,
    confidence real check (confidence between 0 and 1)
);
create index if not exists idx_extracted_objects_verification on public.extracted_objects (verification_id, source_type);

-- ---------- comparison_results ----------
create table if not exists public.comparison_results (
    id uuid primary key default gen_random_uuid(),
    verification_id uuid not null references public.verification_jobs (id) on delete cascade,
    object_id text not null,
    category text not null check (category in ('text', 'formula', 'table', 'chart', 'image', 'structure')),
    expected_content text,
    detected_content text,
    match_status text not null
        check (match_status in ('MATCHED', 'MISMATCH', 'MISSING', 'EXTRA', 'NEEDS_MANUAL_REVIEW')),
    similarity_score real check (similarity_score between 0 and 1)
);
create index if not exists idx_comparison_results_verification on public.comparison_results (verification_id);

-- ---------- detected_errors ----------
create table if not exists public.detected_errors (
    id uuid primary key default gen_random_uuid(),
    verification_id uuid not null references public.verification_jobs (id) on delete cascade,
    error_id text not null,
    category text not null check (category in ('text', 'formula', 'table', 'chart', 'image', 'structure')),
    error_type text not null,
    severity text not null check (severity in ('critical', 'major', 'minor', 'needs_manual_review')),
    page_number integer not null check (page_number >= 1),
    object_id text,
    expected_content text,
    detected_content text,
    coordinates jsonb,
    confidence real not null check (confidence between 0 and 1),
    description text not null,
    review_status text not null default 'open'
        check (review_status in ('open', 'accepted', 'dismissed', 'fixed')),
    created_at timestamptz not null default now(),
    unique (verification_id, error_id)
);
create index if not exists idx_detected_errors_verification on public.detected_errors (verification_id, page_number);
create index if not exists idx_detected_errors_filters on public.detected_errors (verification_id, category, severity);

-- ---------- verification_reports ----------
create table if not exists public.verification_reports (
    id uuid primary key default gen_random_uuid(),
    verification_id uuid not null references public.verification_jobs (id) on delete cascade,
    report_path text,
    annotated_pdf_path text,
    csv_report_path text,
    excel_report_path text,
    created_at timestamptz not null default now()
);

-- ---------- auto-create profile on signup ----------
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
begin
    insert into public.profiles (id, email, full_name)
    values (new.id, new.email, coalesce(new.raw_user_meta_data ->> 'full_name', ''));
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function public.handle_new_user();
