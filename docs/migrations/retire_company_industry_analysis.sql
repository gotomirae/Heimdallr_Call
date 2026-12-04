-- PRD Ref: §7/8/9 · ADR51. Preserve completed requests and block retired queue writes.
begin;

create or replace function public.block_retired_analysis_request()
returns trigger language plpgsql set search_path = pg_catalog as $$
begin
  if tg_table_name = 'kairos_requests' then
    if new.status in ('pending', 'working', 'awaiting_input', 'sending') then
      raise exception 'ANALYSIS_RETIRED';
    end if;
  elsif new.kind in ('company', 'industry')
      and new.status in ('pending', 'working', 'deferred') then
    raise exception 'ANALYSIS_RETIRED';
  end if;
  return new;
end;
$$;

drop trigger if exists block_retired_analysis_request on public.kairos_requests;
create trigger block_retired_analysis_request
before insert or update of status on public.kairos_requests
for each row execute function public.block_retired_analysis_request();

drop trigger if exists block_retired_analysis_request on public.pro_analysis_jobs;
create trigger block_retired_analysis_request
before insert or update of status, kind on public.pro_analysis_jobs
for each row execute function public.block_retired_analysis_request();

commit;
