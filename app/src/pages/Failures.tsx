// Failure log (beta): every application that didn't go through, explained, and what's holding JobForge back.
// The same entries are in a plain text file on this computer (~/.jobforge/logs/failures.log).

import { useQueryClient } from "@tanstack/react-query";
import {
  Bug, CircleHelp, Cog, ExternalLink, FileText, FolderOpen, Globe, History as HistoryIcon, Puzzle, Trash2,
} from "lucide-react";
import { useMemo, useState } from "react";
import type { Go } from "../App";
import {
  Badge, Button, Card, Drawer, Empty, Modal, Notice, PageHeader, Segmented, Spinner, Stat, cx, useToast,
} from "../components/ui";
import { api, del, openExternal, post, put } from "../lib/api";
import { useFailures } from "../lib/hooks";
import type { FailureEntry } from "../lib/types";

type Kind = FailureEntry["kind"];
const KIND: Record<Kind, { label: string; tone: "warn" | "brand" | "info" | "neutral" | "bad"; icon: React.ReactNode; hint: string }> = {
  missing_data: { label: "Missing data", tone: "warn", icon: <CircleHelp className="size-4" />, hint: "answers only you can give" },
  capability: { label: "Capability gaps", tone: "brand", icon: <Puzzle className="size-4" />, hint: "things JobForge can't do yet" },
  site: { label: "Site problems", tone: "info", icon: <Globe className="size-4" />, hint: "closed or broken pages" },
  setup: { label: "Setup", tone: "neutral", icon: <Cog className="size-4" />, hint: "AI provider, logins" },
  bug: { label: "Bugs", tone: "bad", icon: <Bug className="size-4" />, hint: "errors inside JobForge" },
};
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export function FailuresPage({ go }: { go: Go }) {
  const { data, isLoading } = useFailures();
  const qc = useQueryClient();
  const toast = useToast();
  const [kind, setKind] = useState<"all" | Kind>("all");
  const [open, setOpen] = useState<FailureEntry | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [busy, setBusy] = useState("");

  const act = async (name: string, fn: () => Promise<unknown>, done?: string) => {
    setBusy(name);
    try {
      await fn();
      if (done) toast(done, "ok");
      qc.invalidateQueries({ queryKey: ["failures"] });
      qc.invalidateQueries({ queryKey: ["settings"] });
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy("");
    }
  };

  const shown = useMemo(() => (data?.entries ?? []).filter((e) => kind === "all" || e.kind === kind), [data, kind]);
  if (isLoading || !data) return <div className="grid h-64 place-items-center"><Spinner /></div>;
  const s = data.summary;
  const top = s.gaps[0]?.count ?? 1;

  return (
    <>
      <PageHeader eyebrow="Failure log · beta" title="What's *holding it back.*"
        subtitle="Every application that didn't go through, why, and what would fix it. Kept only on this computer."
        actions={<>
          <Button icon={<FileText className="size-4" />} disabled={!s.total}
            onClick={() => act("text", async () => setText((await api<{ text: string }>("/api/failures/text")).text))}>View log file</Button>
          <Button icon={<FolderOpen className="size-4" />} onClick={() => openExternal(data.folder)}>Open folder</Button>
        </>} />

      {!data.enabled && (
        <div className="mb-5"><Notice tone="warn" action={<Button size="sm" loading={busy === "on"}
          onClick={() => act("on", () => put("/api/settings", { failure_log: true }), "Failure log on")}>Turn on</Button>}>
          The failure log is off: new failures aren't being written down.</Notice></div>
      )}

      {s.total === 0 ? (
        <Card>
          <Empty icon={<HistoryIcon className="size-6" />} title="Nothing logged yet"
            action={data.history_failures > 0 ? <Button variant="primary" loading={busy === "rebuild"}
              onClick={() => act("rebuild", () => post("/api/failures/rebuild"), "Built from your history")}>
              Build it from {data.history_failures} past attempts</Button> : undefined}>
            {data.history_failures > 0
              ? "Your history has applications that didn't go through from before the log existed. Build the log from them to see what held them back."
              : "When an application doesn't go through, it shows up here with the reason, the data that was missing and what would fix it."}
          </Empty>
        </Card>
      ) : <>
        <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-5">
          {(Object.keys(KIND) as Kind[]).map((k) => (
            <Stat key={k} label={KIND[k].label} value={s.kinds[k] ?? 0} hint={KIND[k].hint} icon={KIND[k].icon}
              tone={KIND[k].tone} onClick={() => setKind(kind === k ? "all" : k)} />
          ))}
        </div>

        <div className="mb-6 grid gap-5 lg:grid-cols-[1.6fr_1fr]">
          <Card title="Biggest gaps">
            <ol className="space-y-5">
              {s.gaps.slice(0, 6).map((g) => (
                <li key={g.gap}>
                  <div className="flex items-baseline gap-2">
                    <span className="text-[14px] font-semibold">{g.gap}</span>
                    <Badge tone={KIND[g.kind].tone}>{KIND[g.kind].label}</Badge>
                    <span className="ml-auto font-mono text-[13px] font-semibold">{g.count}</span>
                  </div>
                  <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-panel-2">
                    <div className="h-full rounded-full bg-ink/80" style={{ width: `${Math.max(4, (g.count / top) * 100)}%` }} />
                  </div>
                  <p className="mt-2 text-[12.5px] leading-relaxed text-dim">{g.why}</p>
                  <p className="mt-1 text-[12.5px] leading-relaxed"><b>Fix:</b> <span className="text-dim">{g.fix}</span></p>
                  {g.platforms.length > 0 && <div className="mt-1.5 flex flex-wrap gap-1.5">{g.platforms.map(([p, n]) =>
                    <span key={p} className="rounded-md bg-panel-2 px-1.5 py-0.5 font-mono text-[11px] text-dim">{p} · {n}</span>)}</div>}
                </li>
              ))}
            </ol>
          </Card>
          <Card title="Data you haven't given" action={s.missing.length > 0 &&
            <Button size="sm" variant="primary" onClick={() => go("questions")}>Answer now</Button>}>
            {s.missing.length === 0 ? <p className="text-[13px] text-faint">No missing answers held anything up.</p> : (
              <ul className="divide-y divide-line/70">
                {s.missing.map(([q, n]) => (
                  <li key={q} className="flex items-start gap-3 py-2.5 text-[13px]">
                    <span className="min-w-0 flex-1">{q}</span>
                    <span className="shrink-0 font-mono text-[12px] text-faint">{n} job{n === 1 ? "" : "s"}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <Card title={`Every failure · ${shown.length}`} pad={false} action={
          <Segmented value={kind} onChange={setKind}
            options={[{ value: "all", label: "All" }, ...(Object.keys(KIND) as Kind[]).filter((k) => s.kinds[k])
              .map((k) => ({ value: k, label: KIND[k].label }))]} />}>
          <table className="w-full table-fixed text-[13px]">
            <thead>
              <tr className="border-b border-line text-left text-[11.5px] uppercase tracking-wider text-faint">
                <th className="w-[150px] py-2.5 pl-5 font-medium">When</th>
                <th className="py-2.5 font-medium">Job</th>
                <th className="w-[170px] py-2.5 font-medium">Platform</th>
                <th className="w-[230px] py-2.5 pr-5 font-medium">Held back by</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((e, n) => (
                <tr key={`${e.at}-${e.job_id}-${n}`} onClick={() => setOpen(e)}
                  className="cursor-pointer border-b border-line/60 last:border-0 hover:bg-well">
                  <td className="whitespace-nowrap py-3 pl-5 font-mono text-[12px] text-dim">{when(e.at)}</td>
                  <td className="truncate py-3 pr-4"><span className="font-semibold">{e.title}</span> <span className="text-dim">· {e.company}</span></td>
                  <td className="truncate py-3 text-dim">{e.platform}{e.found_on && e.found_on !== e.platform && <span className="text-faint"> via {e.found_on}</span>}</td>
                  <td className="py-3 pr-5"><Badge tone={KIND[e.kind].tone}>{e.gap}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        <div className="mt-5 flex flex-wrap items-center gap-3 text-[12px] text-faint">
          <span>Saved in {data.log_path}</span>
          <div className="flex-1" />
          <Button size="sm" variant="ghost" loading={busy === "rebuild"} onClick={() => act("rebuild", () => post("/api/failures/rebuild"), "Rebuilt from history")}>
            Rebuild from history</Button>
          <Button size="sm" variant="ghost" icon={<Trash2 className="size-3.5" />} loading={busy === "clear"}
            onClick={() => confirm("Delete the failure log? Your application history stays.") && act("clear", () => del("/api/failures"), "Failure log cleared")}>
            Clear</Button>
        </div>
      </>}

      <Drawer open={!!open} onClose={() => setOpen(null)}
        title={open && <div><div className="eyebrow">{KIND[open.kind].label} · {open.status}</div>
          <div className="serif mt-1 text-[22px] leading-tight">{open.title}</div>
          <div className="text-[13px] text-dim">{open.company} · {when(open.at)}</div></div>}
        footer={open && <>
          <Button variant="ghost" icon={<ExternalLink className="size-4" />} onClick={() => openExternal(open.url)}>Open job page</Button>
          <div className="flex-1" />
          {open.proof && <Button icon={<FolderOpen className="size-4" />} onClick={() => openExternal(open.proof)}>Screenshots & transcript</Button>}
        </>}>
        {open && <div className="space-y-5 text-[13.5px]">
          <section><div className="eyebrow mb-1.5">Held back by</div>
            <div className="font-semibold">{open.gap}</div><p className="mt-1 leading-relaxed text-dim">{open.why}</p></section>
          <section><div className="eyebrow mb-1.5">What happened</div><p className="leading-relaxed">{open.summary || "No summary."}</p></section>
          {open.missing.length > 0 && <section><div className="eyebrow mb-1.5">Missing data</div>
            <ul className="list-disc space-y-1 pl-5">{open.missing.map((m) => <li key={m}>{m}</li>)}</ul>
            <Button className="mt-3" size="sm" variant="primary" onClick={() => go("questions")}>Answer on the Questions page</Button></section>}
          <section className="rounded-xl border border-ok/25 bg-tint-green p-4"><div className="eyebrow mb-1.5 text-ok">What would fix it</div>
            <p className="leading-relaxed">{open.fix}</p></section>
          <section><div className="eyebrow mb-1.5">Run</div>
            <div className="grid grid-cols-2 gap-y-1 font-mono text-[12px] text-dim">
              <span>Platform</span><span>{open.platform}{open.found_on && open.found_on !== open.platform ? ` (found on ${open.found_on})` : ""}</span>
              <span>Mode</span><span>{open.mode}</span>
              <span>Reason code</span><span>{open.reason || "none"}</span>
              {open.steps > 0 && <><span>Steps</span><span>{open.steps}</span></>}
              {open.seconds > 0 && <><span>Time</span><span>{open.seconds} s</span></>}
              {open.model && <><span>Model</span><span>{open.model}</span></>}
            </div></section>
          {open.last_steps.length > 0 && <section><div className="eyebrow mb-1.5">Last steps</div>
            <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-xl bg-term p-3 font-mono text-[11.5px] leading-relaxed text-[#cfd5df]">
              {open.last_steps.join("\n")}</pre></section>}
        </div>}
      </Drawer>

      <Modal open={text !== null} onClose={() => setText(null)} wide title="failures.log">
        <pre className={cx("whitespace-pre-wrap font-mono text-[11.5px] leading-relaxed text-dim")}>{text}</pre>
      </Modal>
    </>
  );
}
