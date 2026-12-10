import {
  Ban, Bot, Check, AppWindow, CircleDashed, Globe, KeyRound, LogIn, Mail, MailCheck, Plug, RefreshCw, ShieldCheck, Unplug, X,
} from "lucide-react";
import type { ReactNode } from "react";
import type { Go } from "../App";
import { Badge, Button, Card, PageHeader, Spinner, Switch, cx } from "../components/ui";
import { del, post } from "../lib/api";
import { useAction, useConnections, usePlatformSwitch } from "../lib/hooks";
import type { PlatformInfo } from "../lib/types";

const LEVEL: Record<PlatformInfo["level"], { label: string; tone: "ok" | "brand" | "warn" | "neutral"; hint: string }> = {
  full: { label: "Full automation", tone: "ok", hint: "Its own adapter, end to end" },
  engine: { label: "Form engine", tone: "brand", hint: "Reads and fills any form" },
  login: { label: "Needs login", tone: "warn", hint: "Stops at the sign-in" },
  parked: { label: "Link only", tone: "neutral", hint: "Follows to the company site" },
};

export function ConnectionsPage({ go }: { go: Go }) {
  const { data: c, isLoading, refetch, isFetching } = useConnections();
  const sw = usePlatformSwitch();
  const check = useAction(() => post<{ inbox: number }>("/api/settings/email/check"), (r) => `Gmail works · ${r.inbox} emails in the inbox`);
  const forget = useAction(() => del("/api/settings/email"), "Gmail disconnected");
  const naukri = useAction(() => post<{ logged_in: boolean }>("/api/naukri/login"),
    (r) => r.logged_in ? "Logged in to Naukri" : "Log in to Naukri in the Chrome window that opened");

  if (isLoading || !c) return <div className="grid h-48 place-items-center"><Spinner /></div>;

  return (
    <>
      <PageHeader eyebrow="Connections" title="What it's *plugged into.*"
        subtitle="The apps JobForge works through, how far it goes on each job platform, and what it's allowed to do."
        actions={<Button icon={<RefreshCw className={cx("size-4", isFetching && "animate-spin")} />} onClick={() => refetch()}>Refresh</Button>} />

      <div className="mb-6 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Link icon={<Mail className="size-5" />} name="Gmail" on={c.gmail.connected}
          detail={c.gmail.connected ? c.gmail.address : "Not connected"}
          note="Reads verification codes and links from job sites. Read-only, inbox only."
          actions={c.gmail.connected ? <>
            <Button size="sm" icon={<MailCheck className="size-3.5" />} loading={check.isPending} onClick={() => check.mutate(undefined)}>Test</Button>
            <Button size="sm" variant="ghost" icon={<Unplug className="size-3.5" />} onClick={() => forget.mutate(undefined)}>Disconnect</Button>
          </> : <Button size="sm" variant="primary" onClick={() => go("settings")}>Connect</Button>} />
        <Link icon={<Bot className="size-5" />} name="AI provider" on={c.ai.ok}
          detail={c.ai.ok ? `${c.ai.provider} · ${c.ai.model}` : "Not set up"}
          note="Ranks jobs, reads your resume, answers what your saved answers don't cover."
          actions={<Button size="sm" onClick={() => go("settings")}>{c.ai.ok ? "Change" : "Set up"}</Button>} />
        <Link icon={<AppWindow className="size-5" />} name="Chrome" on={c.chrome.found}
          detail={!c.chrome.found ? "Not installed" : c.chrome.open ? "Open, JobForge window" : "Ready (opens on the next run)"}
          note={`Its own profile, apart from your everyday Chrome. Live view ${c.chrome.live_view ? "on" : "off"}.`} />
        <Link icon={<Globe className="size-5" />} name="Naukri" on={c.naukri.logged_in === true}
          pending={c.naukri.logged_in === null}
          detail={c.naukri.logged_in === true ? "Logged in" : c.naukri.logged_in === false ? "Logged out" : "Checked when the browser is open"}
          note="Applies from your own account through Naukri's apply API."
          actions={c.naukri.logged_in !== true &&
            <Button size="sm" icon={<LogIn className="size-3.5" />} loading={naukri.isPending} onClick={() => naukri.mutate(undefined)}>
              {c.naukri.logged_in === null ? "Open & check" : "Log in"}</Button>} />
      </div>

      <div className="mb-6 grid gap-5 lg:grid-cols-2">
        <Card title="JobForge may">
          <ul className="space-y-2.5 text-[13.5px]">
            {[
              "Search Naukri, LinkedIn and Indeed, and rank jobs against your resume",
              "Open job pages in its own Chrome window, one at a time",
              "Read and fill application forms from your profile and saved answers",
              "Upload your resume, tick the “I'm not a robot” checkbox",
              "Read job-site verification emails in Gmail (read-only)",
              "Make site accounts: only in Review or Auto, and only when you allow it",
              "Send: Review waits for your Send; Auto stays under your daily cap",
            ].map((t) => <li key={t} className="flex gap-2.5"><Check className="mt-0.5 size-4 shrink-0 text-ok" />{t}</li>)}
          </ul>
        </Card>
        <Card title="JobForge never">
          <ul className="space-y-2.5 text-[13.5px]">
            {[
              "Guesses your salary, date of birth, ID numbers, address or references",
              "Claims a skill, degree or experience you don't have",
              "Sends anything in a Dry run, or invents a password",
              "Solves a puzzle captcha: it hands you the tab and waits",
              "Uses LinkedIn Easy Apply or Indeed Apply (parked, by your choice)",
              "Sends your data anywhere but the job site and your AI provider",
            ].map((t) => <li key={t} className="flex gap-2.5"><Ban className="mt-0.5 size-4 shrink-0 text-bad" />{t}</li>)}
          </ul>
        </Card>
      </div>

      <Card title="Platforms · switch applying on or off" pad={false} action={
        <span className="hidden gap-2 md:flex">{Object.values(LEVEL).map((l) => <Badge key={l.label} tone={l.tone}>{l.label}</Badge>)}</span>}>
        <table className="w-full table-fixed text-[13.5px]">
          <thead>
            <tr className="border-b border-line text-left font-mono text-[10.5px] uppercase tracking-wider text-faint">
              <th className="w-[76px] py-2.5 pl-5 font-medium">Apply</th>
              <th className="w-[190px] py-2.5 font-medium">Platform</th>
              <th className="w-[150px] py-2.5 font-medium">Support</th>
              <th className="py-2.5 font-medium">What JobForge does there</th>
              <th className="w-[64px] py-2.5 text-right font-medium">Jobs</th>
              <th className="w-[72px] py-2.5 text-right font-medium">To apply</th>
              <th className="w-[64px] py-2.5 text-right font-medium">Sent</th>
              <th className="w-[72px] py-2.5 text-right font-medium">Need you</th>
              <th className="w-[80px] py-2.5 pr-5 text-right font-medium">Stopped</th>
            </tr>
          </thead>
          <tbody>
            {c.platforms.map((p) => (
              <tr key={p.name} className={cx("border-b border-line/60 last:border-0", (p.jobs === 0 || !p.enabled) && "text-faint",
                !p.enabled && "bg-well")}>
                <td className="py-3 pl-5">
                  <Switch checked={p.enabled} disabled={!sw.ready || sw.busy} label={`Apply on ${p.name}`}
                    onChange={(on) => sw.set(p.name, on)} />
                </td>
                <td className="py-3">
                  <div className="flex items-center gap-2.5">
                    <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-panel-2 text-[12px] font-bold text-dim">{p.name[0]}</span>
                    <span className="truncate font-semibold text-ink">{p.name}</span>
                    {p.accounts > 0 && <span title={`${p.accounts} account(s)`}><KeyRound className="size-3.5 text-brand" /></span>}
                  </div>
                </td>
                <td className="py-3">{p.enabled ? <Badge tone={LEVEL[p.level].tone}>{LEVEL[p.level].label}</Badge>
                  : <Badge>Switched off</Badge>}</td>
                <td className="py-3 pr-4 text-[12.5px] leading-snug text-dim">{p.how}</td>
                <td className="py-3 text-right font-mono text-[13px]" title={p.found ? `${p.found} found on ${p.name}; ${p.jobs} apply on ${p.name} itself` : undefined}>
                  {p.jobs}{p.found > p.jobs ? <span className="block text-[10.5px] text-faint">{p.found} found</span> : null}
                </td>
                <Num v={p.ready} />
                <Num v={p.applied} tone="text-ok" />
                <Num v={p.needs_input} tone="text-warn" />
                <Num v={p.blocked} tone="text-bad" last />
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </>
  );
}

function Num({ v, tone, last }: { v: number; tone?: string; last?: boolean }) {
  return <td className={cx("num py-3 text-right", last && "pr-5", v ? tone ?? "text-ink" : "text-faint/60")}>{v || "–"}</td>;
}

function Link({ icon, name, on, pending, detail, note, actions }:
  { icon: ReactNode; name: string; on: boolean; pending?: boolean; detail: string; note: string; actions?: ReactNode }) {
  return (
    <div className="card-shadow flex flex-col rounded-2xl border border-line bg-panel p-4">
      <div className="flex items-start justify-between">
        <span className={cx("grid size-10 place-items-center rounded-xl", on ? "bg-ink text-bg" : "bg-panel-2 text-dim")}>{icon}</span>
        {pending ? <Badge><CircleDashed className="size-3" />unknown</Badge>
          : on ? <Badge tone="ok" dot>connected</Badge> : <Badge tone="warn"><X className="size-3" />off</Badge>}
      </div>
      <div className="mt-3 text-[15px] font-semibold">{name}</div>
      <div className="truncate text-[12.5px] text-dim" title={detail}>{detail}</div>
      <p className="mt-2 flex-1 text-[12px] leading-relaxed text-faint">{note}</p>
      {actions && <div className="mt-3 flex flex-wrap gap-2">{actions}</div>}
      {!actions && <div className="mt-3 flex items-center gap-1.5 text-[11.5px] text-faint"><ShieldCheck className="size-3.5" />Local to this computer</div>}
    </div>
  );
}

export const ConnectionsIcon = Plug;
