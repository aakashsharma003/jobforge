import {
  CheckCircle2, CircleHelp, CirclePause, CirclePlay, CircleStop, ExternalLink, Hand, LogIn, OctagonX, Rocket, ShieldCheck,
  TriangleAlert, XCircle,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Go } from "../App";
import { Timeline, actionText, clock, kindOf, tally, useTicker } from "../components/Activity";
import { Badge, Button, Card, Empty, Input, Labeled, Notice, PageHeader, Segmented, Toggle, cx, useToast } from "../components/ui";
import { api, fileUrl, openExternal, post } from "../lib/api";
import { MODE_HELP, MODE_LABEL, label, statusTone } from "../lib/format";
import { useOverview } from "../lib/hooks";
import { useLive } from "../lib/live";
import type { Mode, RunResult } from "../lib/types";

export function ApplyPage({ preselect, clearPreselect, go }: { preselect: string[]; clearPreselect: () => void; go: Go }) {
  const live = useLive();
  const { data: ov } = useOverview();
  const run = live.run ?? ov?.run;
  const running = !!run?.running;

  return (
    <>
      <PageHeader eyebrow="Apply" title="One tab, *one job at a time.*"
        subtitle="One job at a time, in the JobForge Chrome window. Its tab glows while JobForge works; press Pause there or here to take over." />
      {ov && !ov.ai.ok && <div className="mb-4"><Notice tone="warn" action={<Button size="sm" onClick={() => go("settings")}>Set up AI</Button>}>
        Form filling needs an AI provider.</Notice></div>}
      {running ? <LiveRun /> : <Setup preselect={preselect} clearPreselect={clearPreselect} capLeft={ov ? ov.daily_cap - ov.sent_today : 0}
        ready={ov?.ready_now ?? 0} skipped={ov?.skip_platforms ?? []} goSettings={() => go("settings")} />}
      {!running && run && run.results.length > 0 && <Results results={run.results} title="Last run" />}
      {!running && run && live.steps.length > 0 && (
        <Card className="mt-5" pad={false} title="Last run, step by step"><Timeline run={run} /></Card>
      )}
    </>
  );
}

function Setup({ preselect, clearPreselect, capLeft, ready, skipped, goSettings }:
  { preselect: string[]; clearPreselect: () => void; capLeft: number; ready: number; skipped: string[]; goSettings: () => void }) {
  const toast = useToast();
  const [mode, setMode] = useState<Mode>("dry_run");
  const [top, setTop] = useState("5");
  const [accounts, setAccounts] = useState(false);
  const [busy, setBusy] = useState(false);
  const [naukri, setNaukri] = useState<boolean | null>(null);
  const live = useLive();

  useEffect(() => {
    api<{ logged_in: boolean | null }>("/api/naukri").then((r) => setNaukri(r.logged_in), () => {});
  }, []);

  const start = async () => {
    setBusy(true);
    try {
      live.clearLog();
      const r = await post<{ total: number }>("/api/apply", {
        mode, job_ids: preselect, top: Number(top) || 5, accounts: mode === "dry_run" ? false : accounts,
      });
      toast(`Started: ${r.total} job${r.total > 1 ? "s" : ""}`, "ok");
      clearPreselect();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  const naukriLogin = async () => {
    try {
      const r = await post<{ logged_in: boolean }>("/api/naukri/login");
      setNaukri(r.logged_in);
      toast(r.logged_in ? "Already logged in to Naukri" : "Log in to Naukri in the Chrome window that opened", "ok");
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  return (
    <div className="grid gap-5 lg:grid-cols-[1.3fr_1fr]">
      <Card title="New run">
        <div className="space-y-5">
          <div>
            <span className="mb-1.5 block text-[13px] font-medium">Mode</span>
            <Segmented<Mode> value={mode} onChange={setMode}
              options={(["dry_run", "review", "auto"] as Mode[]).map((m) => ({ value: m, label: MODE_LABEL[m] }))} />
            <p className="mt-2 text-[12.5px] text-faint">{MODE_HELP[mode]}</p>
          </div>

          {preselect.length > 0 ? (
            <div className="flex items-center justify-between rounded-xl bg-well px-4 py-3 text-[13px]">
              <span>{preselect.length} job{preselect.length > 1 ? "s" : ""} you picked</span>
              <Button size="sm" variant="ghost" onClick={clearPreselect}>Use best fits instead</Button>
            </div>
          ) : (
            <Labeled label="How many" hint={`The best-fit jobs first. ${ready} ready.`}>
              <Input type="number" min={1} max={100} value={top} onChange={(e) => setTop(e.target.value)} className="w-28" />
            </Labeled>
          )}

          {skipped.length > 0 && (
            <div className="flex items-center justify-between gap-3 rounded-xl border border-line bg-well px-4 py-2.5 text-[12.5px] text-dim">
              <span>Never applies on: <b className="text-ink">{skipped.join(", ")}</b></span>
              <Button size="sm" variant="ghost" onClick={goSettings}>Change</Button>
            </div>
          )}
          {mode !== "dry_run" && (
            <Toggle checked={accounts} onChange={setAccounts} label="Create accounts where a site needs one"
              hint="Workday and similar sites. JobForge uses one password, kept encrypted on this computer, and reads the verification email itself." />
          )}
          {mode === "auto" && (
            <Notice tone="warn"><TriangleAlert className="mr-1.5 inline size-4" />
              Auto sends without asking you. {capLeft} left under today's cap.</Notice>
          )}

          <Button variant="primary" size="lg" className="w-full" loading={busy} icon={<Rocket className="size-4" />} onClick={start}>
            Start {MODE_LABEL[mode].toLowerCase()}
          </Button>
        </div>
      </Card>

      <div className="space-y-5">
        <Card title="What JobForge will never do">
          <ul className="space-y-2.5 text-[13px] text-dim">
            {[
              "Guess your salary, date of birth, ID numbers, address or references: it asks you once, then remembers.",
              "Claim a skill or a degree you don't have.",
              "Send in Dry run, or without your Send in Review.",
              "Solve a puzzle captcha: it hands the tab to you and waits.",
            ].map((t) => (
              <li key={t} className="flex gap-2.5"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-ok" />{t}</li>
            ))}
          </ul>
        </Card>
        <Card title="Naukri">
          <div className="flex items-center justify-between gap-4">
            <p className="text-[13px] text-dim">
              {naukri === true ? "Logged in: Naukri jobs apply through your account."
                : naukri === false ? "Not logged in: Naukri jobs are skipped until you log in."
                  : "Applies from your own Naukri account. Log in once in the JobForge browser."}
            </p>
            {naukri !== true && <Button size="sm" icon={<LogIn className="size-4" />} onClick={naukriLogin}>Log in</Button>}
          </div>
        </Card>
      </div>
    </div>
  );
}

function LiveRun() {
  const live = useLive();
  const toast = useToast();
  const { data: ov } = useOverview();
  const run = (live.run ?? ov?.run)!;
  const logRef = useRef<HTMLDivElement>(null);
  const [stick, setStick] = useState(true);
  const [tab, setTab] = useState<"steps" | "log">("steps");
  useTicker();

  useEffect(() => {
    if (stick && logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [live.log, stick, tab]);

  const act = async (path: string, done: string) => {
    try {
      await post(path);
      toast(done);
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  const state = run.your_turn ? "turn" : run.paused ? "paused" : run.stopping ? "stopping" : "working";
  const ring = { working: "hero-wash border-[#f2d0bd] shadow-[0_0_0_3px_rgba(226,83,29,.12),0_20px_50px_-30px_rgba(226,83,29,.6)]",
    paused: "bg-tint-blue border-[#3b74d8]/30", turn: "bg-tint-green border-ok/30", stopping: "bg-panel border-line" }[state];
  const pct = run.total ? ((run.index - 1 + 0.5) / run.total) * 100 : 0;
  const t = tally(run.results);

  return (
    <div className="space-y-5">
      <section className={cx("rounded-[22px] border p-6 transition", ring)}>
        <div className="flex flex-wrap items-start gap-4">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 text-[12.5px]">
              {state === "working" && <span className="pulse-dot size-2 rounded-full bg-brand text-brand" />}
              <span className="eyebrow !text-ink/70">
                {state === "turn" ? "Your turn in the Chrome window" : state === "paused" ? "Paused: you have the tab"
                  : state === "stopping" ? "Stopping after this job" : "Working"}
              </span>
              <Badge tone="brand">{MODE_LABEL[run.mode] ?? run.mode}</Badge>
              <span className="text-faint">job {run.index} of {run.total}</span>
            </div>
            <div className="serif mt-2 truncate text-[30px] font-medium leading-tight">{run.job?.title ?? "Starting…"}</div>
            <div className="truncate text-dim">{run.job?.company}{run.job?.location ? ` · ${run.job.location}` : ""}</div>
            {live.now && state === "working" && (
              <div className="mt-3 inline-flex max-w-full items-center gap-2 rounded-full border border-white/80 bg-white/70 py-1 pl-1 pr-3 text-[12.5px] backdrop-blur">
                <span className={cx("grid size-6 place-items-center rounded-full", kindOf(live.now).tone)}>{kindOf(live.now).icon}</span>
                <span className="font-semibold">{kindOf(live.now).label}</span>
                <span className="truncate text-dim">{actionText(live.now)}</span>
              </div>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            {run.job?.url && <Button variant="ghost" icon={<ExternalLink className="size-4" />} onClick={() => openExternal(run.job!.url!)}>Job page</Button>}
            {run.paused ? (
              <Button variant="primary" icon={<CirclePlay className="size-4" />} onClick={() => act("/api/apply/resume", "Resumed")}>Resume</Button>
            ) : (
              <Button icon={<CirclePause className="size-4" />} disabled={run.your_turn} onClick={() => act("/api/apply/pause", "Paused: the tab is yours")}>
                Pause & take over</Button>
            )}
            <Button icon={<CircleStop className="size-4" />} disabled={run.stopping}
              onClick={() => act("/api/apply/stop", "Stopping after this job")}>Stop after this</Button>
            <Button variant="danger" icon={<OctagonX className="size-4" />} onClick={() => act("/api/apply/stop?now=true", "Stopped")}>Stop now</Button>
          </div>
        </div>
        <div className="mt-5 h-1.5 overflow-hidden rounded-full bg-white/70">
          <div className="h-full rounded-full bg-ink transition-all duration-500" style={{ width: `${pct}%` }} />
        </div>
        {run.your_turn && (
          <div className="mt-4 flex items-center gap-2 rounded-xl border border-ok/30 bg-tint-green px-4 py-3 text-[13px] text-ok">
            <Hand className="size-4" />
            <span className="flex-1">JobForge needs you in its Chrome tab (a captcha or a check). Press Continue when you're done.</span>
            {!live.review && <Button size="sm" variant="ok" onClick={() => act("/api/apply/continue", "Continuing")}>Continue</Button>}
          </div>
        )}
      </section>

      <div className="grid grid-cols-3 gap-3 lg:grid-cols-6">
        {[
          ["Job", `${run.index}/${run.total}`, "bg-panel"],
          ["Sent", t.sent, "bg-tint-green"],
          ["Filled", t.filled, "bg-tint-violet"],
          ["Need you", t.needs, "bg-tint-yellow"],
          ["Stopped", t.stopped, "bg-tint-rose"],
          ["Time", clock(run.started ? Date.now() / 1000 - run.started : 0), "bg-tint-blue"],
        ].map(([k, v, bg]) => (
          <div key={k as string} className={cx("rounded-xl border border-line px-4 py-3", bg as string)}>
            <div className="num text-[22px] font-semibold leading-none">{v}</div>
            <div className="mt-1.5 font-mono text-[10.5px] uppercase tracking-wider text-faint">{k}</div>
          </div>
        ))}
      </div>

      <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
        <Card pad={false} title={tab === "steps" ? "What the agent is doing" : "Raw log"}
          action={<Segmented value={tab} onChange={setTab} options={[{ value: "steps", label: "Steps" }, { value: "log", label: "Raw log" }]} />}>
          {tab === "steps" ? <Timeline run={run} /> : <div ref={logRef} onScroll={(e) => {
            const el = e.currentTarget;
            setStick(el.scrollHeight - el.scrollTop - el.clientHeight < 40);
          }} className="m-3 h-[500px] overflow-auto rounded-xl bg-term px-4 py-3 font-mono text-[12px] leading-[1.75] text-[#d5dae3]" data-selectable>
            {live.log.length === 0 && <div className="text-[#838a98]">Waiting for the first step…<span className="animate-pulse">▍</span></div>}
            {live.log.map((l) => (
              <div key={l.seq} className={cx(
                l.kind === "job" && "mt-3 font-semibold text-[#ffb38a]",
                l.kind === "done" && (l.status === "submitted" ? "text-[#8fd19e]" : l.status === "ready" ? "text-[#ffb38a]"
                  : l.status === "needs_input" ? "text-[#f0c96a]" : "text-[#f09a90]"),
                l.kind === "info" && "mt-2 text-[#9cc3f0]",
                l.kind === "log" && "text-[#d5dae3]",
              )}>
                <span className="mr-2 select-none text-[#5d6573]">{new Date(l.at * 1000).toLocaleTimeString([], { hour12: false })}</span>
                {l.text}
              </div>
            ))}
          </div>}
        </Card>
        <Results results={run.results} title="Done in this run" compact />
      </div>
    </div>
  );
}

const ICON: Record<string, React.ReactNode> = {
  submitted: <CheckCircle2 className="size-4 text-ok" />,
  ready: <CheckCircle2 className="size-4 text-brand" />,
  needs_input: <CircleHelp className="size-4 text-warn" />,
};

function Results({ results, title, compact }: { results: RunResult[]; title: string; compact?: boolean }) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <Card title={title} className={compact ? "" : "mt-5"} pad={false}>
      {results.length === 0 ? <Empty title="Nothing finished yet" /> : (
        <div className={cx("divide-y divide-line/60 overflow-auto", compact && "max-h-[440px]")}>
          {results.map((r, i) => (
            <div key={i} className="px-5 py-3">
              <button onClick={() => setOpen(open === i ? null : i)} className="flex w-full cursor-pointer items-start gap-3 text-left">
                <span className="mt-0.5">{ICON[r.status] ?? <XCircle className="size-4 text-bad" />}</span>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[13.5px] font-medium">{r.job.title}</div>
                  <div className="truncate text-[12.5px] text-dim">{r.job.company}</div>
                </div>
                <div className="text-right">
                  <Badge tone={statusTone(r.status)}>{label(r.status)}</Badge>
                  <div className="mt-1 text-[11.5px] tabular-nums text-faint">{Math.round(r.seconds)}s</div>
                </div>
              </button>
              {open === i && (
                <div className="anim-rise mt-3 space-y-2 pl-7 text-[12.5px] text-dim" data-selectable>
                  {r.reason && <div><span className="text-faint">Why: </span>{r.reason}</div>}
                  {r.summary && <div>{r.summary}</div>}
                  {r.missing?.length > 0 && <div className="text-warn">Needs you: {r.missing.join(" · ")}</div>}
                  {r.screenshot && <img src={fileUrl(r.screenshot)} alt="Form at the end" className="rounded-lg border border-line" />}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
