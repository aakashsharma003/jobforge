// What the agent is doing, as it does it: a strip on every screen, and a step-by-step timeline on the Apply screen.

import {
  BookOpen, Brain, Check, ChevronRight, CircleDot, CirclePause, CirclePlay, FileUp, Hand, Keyboard, ListChecks, Loader2,
  MousePointerClick, ScanSearch, Send, SquareCheck,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { post } from "../lib/api";
import { MODE_LABEL } from "../lib/format";
import { useLive, type Step } from "../lib/live";
import type { RunResult, RunState } from "../lib/types";
import { Button, cx, useToast } from "./ui";

// ---- vocabulary -------------------------------------------------------------------------------------------------
interface Kind { icon: ReactNode; label: string; tone: string }

export function kindOf(step: Pick<Step, "verb" | "text">): Kind {
  const v = step.verb.toLowerCase();
  const t = step.text.toLowerCase();
  const i = (n: ReactNode) => n;
  if (v === "turn") return { icon: i(<Hand className="size-3.5" />), label: "Your turn", tone: "bg-tint-green text-ok" };
  if (v === "phase") {
    if (/think|ai agent|working out|answers/.test(t)) return { icon: i(<Brain className="size-3.5" />), label: "Thinking", tone: "bg-tint-violet text-brand" };
    if (/read|look|scan/.test(t)) return { icon: i(<ScanSearch className="size-3.5" />), label: "Reading", tone: "bg-tint-blue text-[#3b74d8]" };
    if (/send|submit/.test(t)) return { icon: i(<Send className="size-3.5" />), label: "Sending", tone: "bg-tint-green text-ok" };
    if (/check|review|verif/.test(t)) return { icon: i(<ListChecks className="size-3.5" />), label: "Checking", tone: "bg-tint-peach text-brand-2" };
    return { icon: i(<BookOpen className="size-3.5" />), label: "Working", tone: "bg-panel-2 text-dim" };
  }
  if (/upload|file|attach/.test(v)) return { icon: i(<FileUp className="size-3.5" />), label: "Uploading", tone: "bg-tint-peach text-brand-2" };
  if (/type|fill|press|insert/.test(v)) return { icon: i(<Keyboard className="size-3.5" />), label: "Typing", tone: "bg-tint-yellow text-warn" };
  if (/check|select|tick/.test(v)) return { icon: i(<SquareCheck className="size-3.5" />), label: "Choosing", tone: "bg-tint-yellow text-warn" };
  if (/click|tap|hover/.test(v)) return { icon: i(<MousePointerClick className="size-3.5" />), label: "Clicking", tone: "bg-tint-violet text-brand" };
  return { icon: i(<CircleDot className="size-3.5" />), label: "Acting", tone: "bg-panel-2 text-dim" };
}

/** "fill Phone number*: 8619…" → "Phone number*: 8619…" (the icon already says what kind of action). */
export function actionText(step: Step): string {
  if (step.verb === "phase" || step.verb === "turn") return step.text;
  const rest = step.text.startsWith(step.verb) ? step.text.slice(step.verb.length).trim() : step.text;
  return rest.replace(/^(clicking|typing|filling|choosing|selecting|uploading|pressing|checking)\s+/i, "") || step.text;
}

export function useTicker(ms = 1000) {
  const [, set] = useState(0);
  useEffect(() => {
    const t = setInterval(() => set((n) => n + 1), ms);
    return () => clearInterval(t);
  }, [ms]);
}

export const clock = (sec: number) => {
  const s = Math.max(0, Math.round(sec));
  return s >= 3600 ? `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`
    : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

export function tally(results: RunResult[]) {
  const t = { sent: 0, filled: 0, needs: 0, stopped: 0 };
  for (const r of results) {
    if (r.status === "submitted" || r.status === "unconfirmed") t.sent++;
    else if (r.status === "ready") t.filled++;
    else if (r.status === "needs_input") t.needs++;
    else t.stopped++;
  }
  return t;
}

// ---- the strip on every screen ----------------------------------------------------------------------------------
export function AgentBar({ run, onOpen }: { run: RunState; onOpen: () => void }) {
  const { now } = useLive();
  const toast = useToast();
  useTicker();
  const k = now ? kindOf(now) : null;
  const t = tally(run.results);
  const elapsed = run.started ? Date.now() / 1000 - run.started : 0;
  const pct = run.total ? ((run.index - 1 + 0.5) / run.total) * 100 : 0;
  const toggle = async () => {
    try {
      await post(run.paused ? "/api/apply/resume" : "/api/apply/pause");
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  return (
    <div className={cx("relative border-b px-6 py-2.5 transition-colors",
      run.paused ? "border-[#3b74d8]/25 bg-tint-blue" : run.your_turn ? "border-ok/25 bg-tint-green" : "border-[#f2d0bd] bg-tint-violet")}>
      <div className="flex items-center gap-4">
        <span className={cx("size-2.5 shrink-0 rounded-full", run.paused ? "bg-[#3b74d8]" : run.your_turn ? "bg-ok" : "pulse-dot bg-brand text-brand")} />
        <button onClick={onOpen} className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 text-left">
          <span className="num shrink-0 text-[12px] font-semibold">{run.index}/{run.total}</span>
          <span className="truncate text-[13px] font-semibold">{run.job?.company ?? "Starting"}</span>
          {k && now && !run.paused && (
            <span className="flex min-w-0 items-center gap-2 text-[12.5px] text-dim">
              <span className={cx("grid size-5 shrink-0 place-items-center rounded-md", k.tone)}>{k.icon}</span>
              <span className="truncate">{actionText(now)}</span>
            </span>
          )}
          {run.paused && <span className="text-[12.5px] font-medium text-[#3b74d8]">Paused: the tab is yours</span>}
          {run.your_turn && <span className="text-[12.5px] font-medium text-ok">Waiting for you in Chrome</span>}
        </button>
        <span className="hidden shrink-0 gap-3 font-mono text-[11px] text-dim md:flex">
          <span title="Sent">✓ {t.sent}</span><span title="Filled, not sent">◐ {t.filled}</span>
          <span title="Need your answer">? {t.needs}</span><span title="Stopped">✕ {t.stopped}</span>
          <span className="text-faint">{clock(elapsed)}</span>
        </span>
        <Button size="sm" variant="ghost" icon={run.paused ? <CirclePlay className="size-4" /> : <CirclePause className="size-4" />}
          disabled={run.your_turn} onClick={toggle}>{run.paused ? "Resume" : "Pause"}</Button>
        <Button size="sm" onClick={onOpen} icon={<ChevronRight className="size-4" />}>Watch</Button>
      </div>
      <div className="absolute inset-x-0 bottom-0 h-[2px] bg-transparent">
        <div className="h-full bg-brand transition-all duration-700" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

// ---- the timeline ----------------------------------------------------------------------------------------------
export function Timeline({ run }: { run: RunState }) {
  const { steps } = useLive();
  const box = useRef<HTMLDivElement>(null);
  const [follow, setFollow] = useState(true);
  const [openJobs, setOpenJobs] = useState<Record<number, boolean>>({});
  useTicker();

  const groups = useMemo(() => {
    const by = new Map<number, Step[]>();
    for (const s of steps) by.set(s.index, [...(by.get(s.index) ?? []), s]);
    return [...by.entries()].sort((a, b) => a[0] - b[0]);
  }, [steps]);

  useEffect(() => {
    if (follow && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [steps, follow]);

  const resultOf = (index: number) => run.results[index - 1];

  return (
    <div ref={box} onScroll={(e) => {
      const el = e.currentTarget;
      setFollow(el.scrollHeight - el.scrollTop - el.clientHeight < 60);
    }} className="h-[520px] overflow-auto px-5 py-4" data-selectable>
      {groups.length === 0 && (
        <div className="flex items-center gap-3 py-10 text-dim"><Loader2 className="size-4 animate-spin text-brand" />Opening the browser…</div>
      )}
      {groups.map(([index, list]) => {
        const done = resultOf(index);
        const current = !done && index === run.index;
        const open = openJobs[index] ?? (current || index === groups[groups.length - 1][0]);
        const job = done?.job ?? (current ? run.job : null);
        return (
          <div key={index} className="mb-4">
            <button onClick={() => setOpenJobs((o) => ({ ...o, [index]: !open }))}
              className="flex w-full cursor-pointer items-center gap-3 rounded-xl px-2 py-2 text-left hover:bg-well">
              <span className={cx("grid size-6 shrink-0 place-items-center rounded-full text-[11px] font-bold",
                current ? "bg-brand text-white" : done ? (done.status === "submitted" || done.status === "ready" ? "bg-ok text-white" : "bg-panel-2 text-dim") : "bg-panel-2 text-dim")}>
                {current ? <Loader2 className="size-3.5 animate-spin" /> : done && (done.status === "submitted" || done.status === "ready") ? <Check className="size-3.5" /> : index}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13.5px] font-semibold">{job?.title ?? `Job ${index}`}</span>
                <span className="block truncate text-[12px] text-faint">{job?.company}{done ? ` · ${done.status.replace("_", " ")}${done.reason ? `: ${done.reason}` : ""}` : ""}</span>
              </span>
              <span className="font-mono text-[11px] text-faint">{list.length} steps</span>
              <ChevronRight className={cx("size-4 text-faint transition", open && "rotate-90")} />
            </button>
            {open && (
              <ol className="relative ml-[19px] border-l border-line pl-5">
                {list.map((s, i) => {
                  const k = kindOf(s);
                  const live = current && i === list.length - 1;
                  const next = list[i + 1];
                  const took = (next ? next.at : live ? Date.now() / 1000 : s.at) - s.at;
                  const phase = s.verb === "phase" || s.verb === "turn";
                  return (
                    <li key={s.seq} className={cx("relative flex items-start gap-3", phase ? "pb-2 pt-3" : "py-1")}>
                      <span className={cx("absolute -left-[31px] grid size-5 place-items-center rounded-md ring-4 ring-panel", k.tone)}>
                        {live ? <Loader2 className="size-3 animate-spin" /> : k.icon}
                      </span>
                      <span className={cx("min-w-0 flex-1", phase ? "text-[13px] font-semibold" : "text-[12.5px] text-dim")}>
                        {!phase && <span className="mr-1.5 font-mono text-[10.5px] uppercase tracking-wider text-faint">{k.label}</span>}
                        {actionText(s)}
                      </span>
                      {took >= 1 && <span className="shrink-0 font-mono text-[10.5px] text-faint">{clock(took)}</span>}
                    </li>
                  );
                })}
              </ol>
            )}
          </div>
        );
      })}
      {!follow && (
        <div className="sticky bottom-0 flex justify-center">
          <Button size="sm" onClick={() => setFollow(true)}>Follow live</Button>
        </div>
      )}
    </div>
  );
}

export function modeLabel(m: string) {
  return MODE_LABEL[m] ?? m;
}
