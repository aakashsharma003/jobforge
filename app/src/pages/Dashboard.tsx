import { CircleHelp, Gauge, Rocket, Search, Send, Sparkles, TriangleAlert } from "lucide-react";
import type { Go } from "../App";
import { Badge, Button, Card, Empty, Notice, Spinner, Stat } from "../components/ui";
import { post } from "../lib/api";
import { label, statusTone } from "../lib/format";
import { useAction, useOverview } from "../lib/hooks";
import { useLive } from "../lib/live";

export function DashboardPage({ go }: { go: Go }) {
  const { data: ov, isLoading } = useOverview();
  const live = useLive();
  const rank = useAction(() => post("/api/tasks/rank", { limit: 200 }), "Ranking started");
  const search = useAction(() => post("/api/tasks/search", {}), "Search started");

  if (isLoading || !ov) return <div className="grid h-64 place-items-center"><Spinner className="size-6" /></div>;
  const c = ov.counts;
  const tasks = { ...ov.tasks, ...live.tasks };
  const run = live.run ?? ov.run;
  const toApply = ov.ready_now;  // fit score high enough, on a platform you left on
  const capLeft = Math.max(0, ov.daily_cap - ov.sent_today);
  const first = ov.profile?.name.split(" ")[0];
  const maxDay = Math.max(1, ...ov.by_day.map((d) => d.tried));

  return (
    <>
      {/* The hero: pastel wash, mono label, serif headline (the JustHireMe look). */}
      <section className="hero-wash card-shadow mb-6 overflow-hidden rounded-[22px] border border-[#f2d6c8] p-7">
        <div className="flex flex-wrap items-start gap-6">
          <div className="min-w-0 flex-1">
            <div className="eyebrow mb-3 flex items-center gap-2 !text-ink/70">
              <span className={run?.running ? "pulse-dot size-2 rounded-full bg-brand text-brand" : "size-2 rounded-full bg-ok"} />
              {run?.running ? `Applying · ${run.index} of ${run.total}` : "Auto-apply engine ready"}
            </div>
            <h1 className="serif text-[46px] font-medium leading-[1.02]">
              {run?.running ? <>Applying <em className="font-normal italic">while you live.</em></>
                : first ? <>Your applications, <em className="font-normal italic">{first}.</em></> : <>Welcome to <em className="font-normal italic">JobForge.</em></>}
            </h1>
            <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-dim">
              {ov.profile ? <>
                <b className="text-ink">{toApply}</b> jobs ready to apply, out of{" "}
                <b className="text-ink">{Object.values(c).reduce((x, y) => x + (y ?? 0), 0)}</b> in your list.
                JobForge fills each form from your resume and saved answers, asks you only what it can't know, and sends
                only when you say so.</>
                : "Add your resume: JobForge reads it once and fills every application form from it."}
            </p>
            <div className="mt-5 flex flex-wrap gap-2">
              <Button variant="primary" icon={<Rocket className="size-4" />} onClick={() => go("apply")}>
                {run?.running ? "Watch it apply" : "Start applying"}</Button>
              <Button icon={<Search className="size-4" />} loading={tasks.search?.running} onClick={() => search.mutate(undefined)}
                disabled={!ov.profile}>Find jobs</Button>
              <Button icon={<Sparkles className="size-4" />} loading={tasks.rank?.running} onClick={() => rank.mutate(undefined)}
                disabled={!ov.ai.ok || !c.new}>Rank {c.new ? c.new : ""} new</Button>
            </div>
          </div>
          <div className="w-[300px] rounded-2xl border border-white/70 bg-white/70 p-4 backdrop-blur">
            <div className="eyebrow !text-faint">Now</div>
            <div className="mt-1.5 text-[13.5px] font-semibold">
              {run?.running ? `${run.job?.title ?? "Starting"} · ${run.index}/${run.total}` : "Ready for the next run."}
            </div>
            {run?.running && <div className="text-[12.5px] text-dim">{run.job?.company}{run.paused ? " · paused" : ""}</div>}
            <div className="mt-3 border-t border-line pt-3 font-mono text-[11px] leading-5 text-faint">
              <div>sent today · {ov.sent_today}/{ov.daily_cap}</div>
              <div>ai · {ov.ai.ok ? `${ov.ai.provider} / ${ov.ai.model}` : "not set up"}</div>
              <div>mail · {ov.mailbox ? "connected" : "off"}</div>
            </div>
          </div>
        </div>
      </section>

      <div className="mb-5 space-y-2">
        {!ov.profile && <Notice tone="brand" action={<Button size="sm" variant="primary" onClick={() => go("profile")}>Add resume</Button>}>
          JobForge reads your resume once to learn your skills and the jobs you want.</Notice>}
        {!ov.ai.ok && <Notice tone="warn" action={<Button size="sm" onClick={() => go("settings")}>Set up AI</Button>}>
          <TriangleAlert className="mr-1.5 inline size-4" />No AI provider yet: ranking and form filling need one (Gemini has a free tier).</Notice>}
        {ov.info_error && <Notice tone="bad">my_info.yaml has a problem: {ov.info_error}</Notice>}
        {ov.pending_questions > 0 && (
          <Notice tone="warn" action={<Button size="sm" onClick={() => go("questions")}>Answer</Button>}>
            <CircleHelp className="mr-1.5 inline size-4" />
            {ov.pending_questions} question{ov.pending_questions > 1 ? "s" : ""} only you can answer {(c.needs_input ?? 0) > 0 && `· ${c.needs_input} job${c.needs_input! > 1 ? "s" : ""} waiting on them`}
          </Notice>
        )}
      </div>

      <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Sent today" value={<>{ov.sent_today}<span className="text-[16px] text-faint">/{ov.daily_cap}</span></>}
          hint={`${capLeft} left under your daily cap`} icon={<Send className="size-4" />} tone="ok" />
        <Stat label="Ready to apply" value={toApply} hint={`fit score ${ov.min_score}+`} icon={<Rocket className="size-4" />}
          tone="info" onClick={() => go("jobs")} />
        <Stat label="Waiting on you" value={c.needs_input ?? 0} hint={`${ov.pending_questions} open questions`}
          icon={<CircleHelp className="size-4" />} tone="warn" onClick={() => go("questions")} />
        <Stat label="Sent this week" value={ov.sent_week} hint={`${ov.outcomes.submitted ?? 0} confirmed in total`}
          icon={<Gauge className="size-4" />} tone="neutral" onClick={() => go("history")} />
      </div>

      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <Card title="Last 14 days" action={<span className="font-mono text-[11px] text-faint">▮ sent  ▯ tried</span>}>
          {ov.by_day.length === 0 ? (
            <Empty title="No applications yet">Your activity shows up here once JobForge starts applying.</Empty>
          ) : (
            <div className="flex items-end gap-2 pt-2">
              {ov.by_day.map((d) => (
                <div key={d.day} className="group flex flex-1 flex-col items-center gap-1.5" title={`${d.day}: ${d.sent} sent of ${d.tried} tried`}>
                  <div className="flex h-36 w-full items-end justify-center">
                    <div className="flex w-full max-w-7 flex-col justify-end overflow-hidden rounded-t-md bg-[#e4e7ed]" style={{ height: `${(d.tried / maxDay) * 100}%` }}>
                      <div className="w-full bg-ink" style={{ height: `${d.tried ? (d.sent / d.tried) * 100 : 0}%` }} />
                    </div>
                  </div>
                  <span className="num text-[10.5px] text-faint">{d.day.slice(8)}</span>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card title="Your pipeline">
          <div className="space-y-2.5">
            {(["new", "ranked", "ready", "needs_input", "blocked", "submitted", "skipped", "closed"] as const).map((s) => {
              const n = c[s] ?? 0;
              const total = Object.values(c).reduce((a, b) => a + (b ?? 0), 0) || 1;
              return (
                <button key={s} onClick={() => go("jobs")} className="flex w-full cursor-pointer items-center gap-3 text-left">
                  <Badge tone={statusTone(s)} className="w-24 justify-center">{label(s)}</Badge>
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#e4e7ed]">
                    <div className="h-full rounded-full bg-ink/80" style={{ width: `${(n / total) * 100}%` }} />
                  </div>
                  <span className="num w-10 text-right text-[13px] text-dim">{n}</span>
                </button>
              );
            })}
          </div>
        </Card>
      </div>
    </>
  );
}
