-- PRD Ref: §10 · ADR53 · cron_dispatch.sql 다음에 실행 (선택)
-- macro_daily.yml 정시 시작 = pg_cron → workflow_dispatch. GitHub schedule(07:05·07:45·08:35 KST)은
-- 몇 시간 늦을 수 있다(T166·T228). 07시 정시가 필요해지면 Supabase SQL Editor에서 실행한다. 재실행 안전.
-- 확인: select jobname, schedule, active from cron.job where jobname like 'heimdallr-macro-%';
select cron.unschedule(jobid) from cron.job where jobname like 'heimdallr-macro-%';
-- 07:05 KST = 22:05 UTC(전날), 매일. 같은 KST 날짜·미국 거래일이면 수집기가 기록을 건너뛴다.
select cron.schedule('heimdallr-macro-0705', '5 22 * * *',
  $$select heimdallr_ops.dispatch_workflow('macro_daily.yml', '{"trigger": "pg_cron 07:05"}')$$);
