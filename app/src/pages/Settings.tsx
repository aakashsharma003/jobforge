import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, KeyRound, Mail, Save } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, Input, Labeled, PageHeader, Spinner, Switch, Toggle, cx } from "../components/ui";
import { post, put } from "../lib/api";
import { useAction, usePlatformSwitch, useSettings } from "../lib/hooks";
import type { Settings } from "../lib/types";

export function SettingsPage() {
  const { data, isLoading } = useSettings();
  const qc = useQueryClient();
  if (isLoading || !data) return <div className="grid h-48 place-items-center"><Spinner /></div>;
  return (
    <>
      <PageHeader eyebrow="Settings" title="Tune *the engine.*" subtitle={`Your data stays on this computer, in ${data.home}`}
        actions={<Button onClick={() => post("/api/onboarding", { done: false }).then(() => qc.invalidateQueries())}>Run setup again</Button>} />
      <div className="grid gap-5 lg:grid-cols-2">
        <AiCard data={data} />
        <ApplyCard data={data} />
        <MailCard data={data} />
        <BrowserCard data={data} />
        <PlatformsCard data={data} />
      </div>
    </>
  );
}

function useSave() {
  return useAction((body: Partial<Settings["settings"]>) => put("/api/settings", body), "Saved");
}

function AiCard({ data }: { data: Settings }) {
  const [provider, setProvider] = useState(data.settings.provider || data.providers.find((p) => p.key_set)?.name || "gemini");
  const [key, setKey] = useState("");
  const [model, setModel] = useState(data.settings.model);
  const spec = data.providers.find((p) => p.name === provider);
  const save = useSave();
  const saveKey = useAction(() => post("/api/settings/key", { provider, key }), "Key saved");

  return (
    <Card title="AI provider">
      <div className="space-y-4">
        <div className="grid grid-cols-4 gap-2">
          {data.providers.map((p) => (
            <button key={p.name} onClick={() => setProvider(p.name)} aria-pressed={provider === p.name}
              className={cx("relative cursor-pointer rounded-lg border px-2 py-2 text-[12.5px] capitalize transition",
                provider === p.name ? "border-ink/50 bg-tint-violet text-ink" : "border-line text-dim hover:text-ink")}>
              {p.name}
              {(p.key_set || !p.needs_key) && <CheckCircle2 className="absolute right-1 top-1 size-3 text-ok" />}
            </button>
          ))}
        </div>
        {spec?.needs_key && (
          <Labeled label="API key" hint={spec.key_set ? `Saved (${spec.key_hint}). Paste a new one to replace it.` : "Kept in keys.env on this computer, readable by you only."}>
            <div className="flex gap-2">
              <Input type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder={spec.key_set ? spec.key_hint : "Paste key"} />
              <Button icon={<KeyRound className="size-4" />} disabled={key.trim().length < 8} loading={saveKey.isPending}
                onClick={() => saveKey.mutate(undefined, { onSuccess: () => setKey("") })}>Save</Button>
            </div>
          </Labeled>
        )}
        <Labeled label="Model" hint={`Empty uses ${spec?.model}.`}>
          <Input value={model} onChange={(e) => setModel(e.target.value)} placeholder={spec?.model} />
        </Labeled>
        <Button variant="primary" icon={<Save className="size-4" />} loading={save.isPending}
          onClick={() => save.mutate({ provider, model })}>Use {provider}</Button>
      </div>
    </Card>
  );
}

function ApplyCard({ data }: { data: Settings }) {
  const s = data.settings;
  const [cap, setCap] = useState(String(s.daily_cap));
  const [score, setScore] = useState(String(s.min_score));
  const [skip, setSkip] = useState(s.skip_companies.join(", "));
  const save = useSave();
  return (
    <Card title="Applying">
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <Labeled label="Daily cap" hint="Most sends in a day (auto mode)."><Input type="number" min={1} value={cap} onChange={(e) => setCap(e.target.value)} /></Labeled>
          <Labeled label="Minimum fit score" hint="Jobs below it aren't applied to."><Input type="number" min={0} max={100} value={score} onChange={(e) => setScore(e.target.value)} /></Labeled>
        </div>
        <Labeled label="Never apply to" hint="Companies, comma separated (your current employer, say).">
          <Input value={skip} onChange={(e) => setSkip(e.target.value)} />
        </Labeled>
        <Button variant="primary" icon={<Save className="size-4" />} loading={save.isPending}
          onClick={() => save.mutate({ daily_cap: Number(cap), min_score: Number(score), skip_companies: skip.split(",") })}>Save</Button>
      </div>
    </Card>
  );
}

function MailCard({ data }: { data: Settings }) {
  const [address, setAddress] = useState(data.mailbox);
  const [pw, setPw] = useState("");
  const save = useAction(() => post<{ inbox: number }>("/api/settings/email", { address, app_password: pw }),
    (r) => `Connected · ${r.inbox} emails in the inbox`);
  return (
    <Card title="Email for verification codes" action={data.mailbox ? <Badge tone="ok" dot>connected</Badge> : <Badge>off</Badge>}>
      <div className="space-y-4">
        <p className="text-[13px] text-dim">Sites like Workday email a code or link when an account is made. With Gmail connected, JobForge reads it itself (read-only).</p>
        <Labeled label="Gmail address"><Input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="you@gmail.com" /></Labeled>
        <Labeled label="App password" hint="Google account → Security → App passwords. Not your Gmail password.">
          <Input type="password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="xxxx xxxx xxxx xxxx" />
        </Labeled>
        <Button icon={<Mail className="size-4" />} loading={save.isPending} disabled={!address.includes("@") || pw.length < 8}
          onClick={() => save.mutate(undefined, { onSuccess: () => setPw("") })}>Check & save</Button>
      </div>
    </Card>
  );
}

function BrowserCard({ data }: { data: Settings }) {
  const s = data.settings;
  const save = useSave();
  const [dwell, setDwell] = useState(String(s.live_dwell_ms));
  return (
    <Card title="Browser" action={data.chrome ? <Badge tone="ok" dot>Chrome found</Badge> : <Badge tone="bad">Chrome missing</Badge>}>
      <div className="space-y-5">
        <Toggle checked={s.live_view} onChange={(v) => save.mutate({ live_view: v })} label="Live view in the tab"
          hint="Glowing border, status bar and the Pause button. The page is locked while JobForge works." />
        <Toggle checked={s.headless} onChange={(v) => save.mutate({ headless: v })} label="Hidden browser"
          hint="No window. Captchas and logins then can't be handed to you." />
        <Toggle checked={s.failure_log} onChange={(v) => save.mutate({ failure_log: v })} label="Failure log (beta)"
          hint={`Writes every application that doesn't go through, with the reason, missing data and the last steps, to ${data.home}/logs/failures.log. Only on this computer.`} />
        <Labeled label="Highlight time (ms)" hint="How long each field glows before JobForge acts on it.">
          <div className="flex gap-2">
            <Input type="number" min={0} max={3000} value={dwell} onChange={(e) => setDwell(e.target.value)} className="w-32" />
            <Button onClick={() => save.mutate({ live_dwell_ms: Number(dwell) })}>Save</Button>
          </div>
        </Labeled>
        {s.headless && <p className="text-[12.5px] text-faint">Changes apply the next time the browser opens.</p>}
      </div>
    </Card>
  );
}

const PLATFORM_NOTE: Record<string, string> = {
  LinkedIn: "Easy Apply is parked; on = follow the link to the company's site",
  Indeed: "Indeed Apply is parked; on = follow the link to the company's site",
  Naukri: "Applies from your Naukri login, within your daily cap",
  Workday: "Makes an account per company (with your OK), reads the code from Gmail",
  Greenhouse: "Form engine", Lever: "Form engine",
  SuccessFactors: "Needs a site account", Oracle: "Needs a site account",
  "Company site": "Any other careers page",
};

function PlatformsCard({ data }: { data: Settings }) {
  const sw = usePlatformSwitch();
  const off = data.settings.skip_platforms;
  const others = off.filter((p) => !data.popular_platforms.includes(p));
  return (
    <Card title="Apply on these platforms" className="lg:col-span-2"
      action={<span className="font-mono text-[11px] text-faint">{off.length ? `${off.length} switched off` : "all on"}</span>}>
      <p className="mb-4 text-[13px] text-dim">
        Switch a platform off and JobForge never applies to its jobs: not jobs whose form is there, not jobs found there
        that link to a company's site, and it stops if a link moves there while applying. Not from the best-fit list, not
        even for a job you pick by hand. The jobs still show in your list. Every other platform is in Connections.
      </p>
      <div className="grid gap-x-8 gap-y-1 md:grid-cols-2 xl:grid-cols-3">
        {data.popular_platforms.map((name) => (
          <div key={name} className="flex items-center justify-between gap-4 border-b border-line/60 py-3">
            <div className="min-w-0">
              <div className={cx("text-[14px] font-semibold", off.includes(name) && "text-faint line-through decoration-1")}>{name}</div>
              <div className="truncate text-[12px] text-faint">{PLATFORM_NOTE[name] ?? ""}</div>
            </div>
            <Switch checked={!off.includes(name)} disabled={sw.busy} label={`Apply on ${name}`} onChange={(on) => sw.set(name, on)} />
          </div>
        ))}
      </div>
      {others.length > 0 && <p className="mt-3 text-[12.5px] text-faint">Also off: {others.join(", ")}</p>}
    </Card>
  );
}
