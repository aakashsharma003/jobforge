// The backend's event stream: one WebSocket for the whole app, reconnecting by itself, catching up on missed events
// (`since`). Data screens refresh when the backend says their data changed; the apply screen reads the live log.

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { current } from "./api";
import type { LiveEvent, Review, RunResult, RunState, TaskState } from "./types";

export interface LogLine {
  seq: number;
  at: number;
  text: string;
  kind: "log" | "job" | "done" | "info";
  status?: string;
}

/** One thing the agent did: a phase ("Reading the page") or an action ("Typing … into City"). */
export interface Step {
  seq: number;
  at: number;
  verb: string;   // phase | turn | click | fill | type | press | check | select | upload | …
  text: string;
  index: number;  // which job of the run
}

interface Live {
  connected: boolean;
  steps: Step[];          // this run's steps, newest last
  now: Step | null;       // what the agent is doing this moment
  log: LogLine[];
  run: RunState | null;
  review: Review | null;
  tasks: Record<string, TaskState>;
  lastResult: RunResult | null;
  clearLog: () => void;
}

const LiveContext = createContext<Live | null>(null);
const MAX_LOG = 800;

export function LiveProvider({ children, onToast }: { children: ReactNode; onToast: (t: string, tone?: string) => void }) {
  const qc = useQueryClient();
  const [connected, setConnected] = useState(false);
  const [log, setLog] = useState<LogLine[]>([]);
  const [run, setRun] = useState<RunState | null>(null);
  const [review, setReview] = useState<Review | null>(null);
  const [tasks, setTasks] = useState<Record<string, TaskState>>({});
  const [lastResult, setLastResult] = useState<RunResult | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [now, setNow] = useState<Step | null>(null);
  const since = useRef(0);
  const opened = useRef(Date.now() / 1000);  // events from before the app opened are history: no toasts for them
  const toast = useRef(onToast);
  toast.current = onToast;

  useEffect(() => {
    let ws: WebSocket | null = null;
    let stopped = false;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const add = (line: LogLine) => setLog((l) => (l.length >= MAX_LOG ? [...l.slice(-MAX_LOG + 1), line] : [...l, line]));

    const handle = (e: LiveEvent) => {
      since.current = Math.max(since.current, e.seq);
      switch (e.kind) {
        case "log":
          add({ seq: e.seq, at: e.at, text: String(e.data.text ?? ""), kind: "log" });
          break;
        case "activity": {
          const st: Step = { seq: e.seq, at: e.at, verb: String(e.data.verb ?? ""), text: String(e.data.text ?? ""),
                             index: Number(e.data.index ?? 0) };
          setNow(st);
          setSteps((all) => {
            const last = all[all.length - 1];
            if (last && last.text === st.text && last.index === st.index) return all;  // the same step again
            return all.length >= 600 ? [...all.slice(-599), st] : [...all, st];
          });
          break;
        }
        case "snapshot":
          setRun(e.data.run as RunState);
          setReview((e.data.review as Review | null) ?? null);
          setTasks((e.data.tasks as Record<string, TaskState>) ?? {});
          break;
        case "job_start":
          if (e.data.index === 1) setSteps([]);
          add({ seq: e.seq, at: e.at, kind: "job",
                text: `${e.data.index}/${e.data.total} · ${e.data.job?.title ?? ""} @ ${e.data.job?.company ?? ""}` });
          break;
        case "job_done":
          setLastResult(e.data as RunResult);
          add({ seq: e.seq, at: e.at, kind: "done", status: e.data.status,
                text: `${e.data.status}${e.data.reason ? ` · ${e.data.reason}` : ""} (${Math.round(e.data.seconds ?? 0)}s)` });
          break;
        case "run_done":
          setNow(null);
          add({ seq: e.seq, at: e.at, kind: "info", text: `Run finished · AI calls: ${e.data.usage?.calls ?? 0}` });
          if (e.at >= opened.current) toast.current("Apply run finished", "ok");
          qc.invalidateQueries();
          break;
        case "run_state":
          setRun(e.data as RunState);
          break;
        case "review":
          setReview((e.data as Review | null) ?? null);
          break;
        case "task": {
          const t = e.data as TaskState;
          setTasks((all) => ({ ...all, [t.kind]: t }));
          if (!t.running && t.finished && e.at >= opened.current) toast.current(t.error ? `${t.label}: ${t.error}` : `${t.label}: done`, t.error ? "bad" : "ok");
          break;
        }
        case "data_changed":
          qc.invalidateQueries();
          break;
      }
    };

    const open = () => {
      if (stopped) return;
      let b;
      try {
        b = current();
      } catch {
        timer = setTimeout(open, 500);
        return;
      }
      const url = `${b.base.replace(/^http/, "ws")}/api/events?token=${encodeURIComponent(b.token)}&since=${since.current}`;
      ws = new WebSocket(url);
      ws.onopen = () => {
        retry = 0;
        setConnected(true);
      };
      ws.onmessage = (m) => {
        try {
          handle(JSON.parse(m.data) as LiveEvent);
        } catch {
          /* a malformed event is skipped */
        }
      };
      ws.onclose = () => {
        setConnected(false);
        if (!stopped) timer = setTimeout(open, Math.min(8000, 400 * 2 ** retry++));
      };
      ws.onerror = () => ws?.close();
    };
    open();
    return () => {
      stopped = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, [qc]);

  const value = useMemo<Live>(
    () => ({ connected, steps, now, log, run, review, tasks, lastResult,
             clearLog: () => { setLog([]); setSteps([]); setNow(null); } }),
    [connected, steps, now, log, run, review, tasks, lastResult],
  );
  return <LiveContext.Provider value={value}>{children}</LiveContext.Provider>;
}

export function useLive(): Live {
  const v = useContext(LiveContext);
  if (!v) throw new Error("useLive outside LiveProvider");
  return v;
}
