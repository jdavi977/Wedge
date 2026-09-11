-- Wedge database schema — the two tables the pipeline reads and writes.
--
-- For a fresh Supabase project: open SQL Editor → New query, paste this file,
-- and Run. It is idempotent, so re-running it against a project that already
-- has the tables is a no-op.
--
-- Mirrors what app/clients/supabase.py reads and writes. The backend connects
-- with the service-role key, which bypasses row-level security; RLS is enabled
-- with no policies so the project's public anon key can read nothing.

-- Run lifecycle: pending → preflight_ready → running → done | failed
-- (RunStatus in app/schemas/runs.py).
do $$
begin
    create type idea_run_status as enum (
        'pending', 'preflight_ready', 'running', 'done', 'failed'
    );
exception
    when duplicate_object then null;
end
$$;

create table if not exists idea_runs (
    id                   uuid primary key default gen_random_uuid(),
    idea                 text not null,
    status               idea_run_status not null default 'pending',
    competitors_json     jsonb not null default '[]'::jsonb,
    quotes_json          jsonb not null default '{}'::jsonb,
    coverage_json        jsonb,
    partial_sources_json jsonb,
    -- FailureReason in app/schemas/runs.py.
    failure_reason       text check (
        failure_reason in ('server_restart', 'sources_below_threshold', 'internal_error')
    ),
    created_at           timestamptz not null default now(),
    updated_at           timestamptz not null default now()
);

-- One row per synthesised gap. gap_id restarts at gap_001 every run, so the
-- key is (run_id, gap_id), not gap_id alone.
create table if not exists gaps (
    run_id                   uuid not null references idea_runs (id) on delete cascade,
    gap_id                   text not null,
    gap                      text not null,
    spread                   integer not null,
    competitors_present_json jsonb not null,
    evidence_quote_ids_json  jsonb not null,
    ordinal                  integer not null,
    primary key (run_id, gap_id)
);

-- GET /runs lists done runs newest-first, paginated on updated_at.
create index if not exists idea_runs_status_updated_at_idx
    on idea_runs (status, updated_at desc);

-- The feed shows updated_at as a run's completion time, so it has to move on
-- every status change.
create or replace function set_updated_at() returns trigger
language plpgsql as $$
begin
    new.updated_at = now();
    return new;
end
$$;

drop trigger if exists idea_runs_set_updated_at on idea_runs;
create trigger idea_runs_set_updated_at
    before update on idea_runs
    for each row execute function set_updated_at();

alter table idea_runs enable row level security;
alter table gaps enable row level security;

-- Make the new tables visible to the REST API immediately.
notify pgrst, 'reload schema';
