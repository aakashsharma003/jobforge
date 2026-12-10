// First run: everything JobForge needs, asked in the app. Nothing to edit by hand, nothing in code.

import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, ArrowRight, Bot, Briefcase, Check, CircleHelp, ExternalLink, FileText, Globe, KeyRound, Loader2, Mail, MapPin,
  MonitorDown, Rocket, ShieldCheck, Sparkles, ToggleRight, Upload, UserRound,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  AddressFields, Chips, EducationEditor, ExperienceEditor, PersonalFields, Section, UpfrontAnswers, type Patch,
} from "../components/DetailsForm";
import { Button, Input, Labeled, Notice, Switch, cx, useToast } from "../components/ui";
import { api, openExternal, post, put } from "../lib/api";
import { useMe, useOnboarding, useOverview, useSettings, useSystem } from "../lib/hooks";
import { useLive } from "../lib/live";
import type { MeData } from "../lib/types";

const STEPS = [
  { id: "welcome", label: "Welcome", icon: <Sparkles className="size-4" /> },
  { id: "ai", label: "AI provider", icon: <Bot className="size-4" /> },
  { id: "resume", label: "Your resume", icon: <FileText className="size-4" /> },
  { id: "details", label: "Contact details", icon: <UserRound className="size-4" /> },
  { id: "career", label: "Experience & skills", icon: <Briefcase className="size-4" /> },
  { id: "answers", label: "Only you know", icon: <CircleHelp className="size-4" /> },
  { id: "prefs", label: "Jobs you want", icon: <MapPin className="size-4" /> },
  { id: "platforms", label: "Platforms", icon: <ToggleRight className="size-4" /> },
  { id: "gmail", label: "Gmail (optional)", icon: <Mail className="size-4" /> },
  { id: "browser", label: "Browser", icon: <Globe className="size-4" /> },
  { id: "done", label: "Ready", icon: <Rocket className="size-4" /> },
] as const;
type StepId = (typeof STEPS)[number]["id"];

const KEY_LINKS: Record<string, { url: string; note: string }> = {
  gemini: { url: "https://aistudio.google.com/apikey", note: "Free tier, enough for daily use. Recommended." },
  groq: { url: "https://console.groq.com/keys", note: "Free tier, very fast." },
  openai: { url: "https://platform.openai.com/api-keys", note: "Paid, pay as you go." },
  anthropic: { url: "https://console.anthropic.com/settings/keys", note: "Paid, pay as you go." },
  openrouter: { url: "https://openrouter.ai/keys", note: "One key for many models." },
  deepseek: { url: "https://platform.deepseek.com/api_keys", note: "Paid, low cost." },
  ollama: { url: "https://ollama.com/download", note: "Runs on your own computer. No key, needs a strong laptop." },
};

export function Onboarding({ onDone }: { onDone: () => void }) {
  const { data: ob } = useOnboarding();
  const [step, setStep] = useState<StepId>("welcome");
  const [me, setMe] = useState<MeData | null>(null);
  const [upfront, setUpfront] = useState<string[]>([]);
  const [dirty, setDirty] = useState(false);
  const meQuery = useMe();
  const qc = useQueryClient();
  const toast = useToast();
  const i = STEPS.findIndex((s) => s.id === step);

  useEffect(() => {
    if (meQuery.data && !dirty) {
      setMe(meQuery.data.data);
      setUpfront(meQuery.data.upfront);
    }
  }, [meQuery.data, dirty]);

  const patch: Patch = (fn) => { setDirty(true); setMe((d) => (d ? fn(d) : d)); };

  const saveMe = async () => {
    if (!me || !dirty) return true;
    try {
      await put("/api/me", me);
      setDirty(false);
      qc.invalidateQueries();
      return true;
    } catch (e) {
      toast((e as Error).message, "bad");
      return false;
    }
  };

  const go = async (to: number) => {
    if (["details", "career", "answers"].includes(step) && !(await saveMe())) return;
    setStep(STEPS[Math.max(0, Math.min(STEPS.length - 1, to))].id);
  };
  const next = () => go(i + 1);
  const back = () => go(i - 1);

  const finish = async () => {
    await post("/api/onboarding", { done: true });
    qc.invalidateQueries();
    onDone();
  };

  const done = (id: StepId) => {
    const s = ob?.steps;
    if (!s) return false;
    return ({ ai: s.ai, resume: s.resume, details: s.details, answers: s.answers, prefs: s.preferences, gmail: s.gmail,
              browser: s.browser } as Record<string, boolean>)[id] ?? false;
  };

  return (
    <div className="flex h-full">
      <aside className="flex w-[260px] shrink-0 flex-col border-r border-line bg-side px-5 py-7">
        <div className="mb-8 flex items-center gap-2.5">
          <div className="serif grid size-9 place-items-center rounded-[10px] bg-ink text-[19px] font-semibold italic text-bg">J</div>
          <div>
            <div className="text-[15px] font-bold leading-tight">JobForge</div>
            <div className="font-mono text-[10px] uppercase tracking-[.14em] text-faint">setup</div>
          </div>
        </div>
        <ol className="space-y-0.5">
          {STEPS.map((s, n) => (
            <li key={s.id}>
              <button onClick={() => go(n)}
                className={cx("flex h-9 w-full cursor-pointer items-center gap-3 rounded-[10px] px-3 text-[13px] font-semibold transition",
                  s.id === step ? "bg-panel text-ink shadow-[0_0_0_1px_#dde1e8]" : "text-dim hover:bg-panel/60")}>
                <span className={cx("grid size-5 place-items-center rounded-full text-[10px]",
                  done(s.id) ? "bg-ok text-white" : s.id === step ? "bg-brand text-white" : "bg-panel-2 text-faint")}>
                  {done(s.id) ? <Check className="size-3" /> : n + 1}
                </span>
                {s.label}
              </button>
            </li>
          ))}
        </ol>
        <div className="mt-auto flex gap-2 text-[11.5px] leading-relaxed text-faint">
          <ShieldCheck className="mt-0.5 size-4 shrink-0" />
          Everything stays on this computer{ob?.home ? `, in ${ob.home}` : ""}. Only the job sites and your AI provider see what they need.
        </div>
      </aside>

      <main className="min-w-0 flex-1 overflow-auto">
        <div key={step} className="anim-fade mx-auto max-w-[860px] px-10 py-10">
          <div className="eyebrow mb-2">Step {i + 1} of {STEPS.length}</div>
          {step === "welcome" && <Welcome />}
          {step === "ai" && <AiStep />}
          {step === "resume" && <ResumeStep onRead={() => { setDirty(false); meQuery.refetch(); }} />}
          {step === "details" && (me ? <>
            <Title t="How should employers *reach you?*" s="Read from your resume. Fix anything that's off: these go on every form." />
            <Section title="Contact"><PersonalFields data={me} patch={patch} /></Section>
            <Section title="Address" hint="Many forms ask for it. Leave out what you'd rather not share: JobForge asks before guessing."><AddressFields data={me} patch={patch} /></Section>
          </> : <NeedResume go={() => setStep("resume")} />)}
          {step === "career" && (me ? <>
            <Title t="Your experience, *as forms want it.*" s="Workday and others ask for every job and degree separately. Dates as MM/YYYY." />
            <Section title="Work experience"><ExperienceEditor data={me} patch={patch} /></Section>
            <Section title="Education"><EducationEditor data={me} patch={patch} /></Section>
            <Section title="Skills" hint="Used to rank jobs and to answer skill questions."><Chips values={me.skills} placeholder="Java, Spring Boot, SQL…" onChange={(v) => patch((d) => ({ ...d, skills: v }))} /></Section>
          </> : <NeedResume go={() => setStep("resume")} />)}
          {step === "answers" && (me ? <>
            <Title t="Things only *you* can answer." s="JobForge never guesses these. Answer once, and every form that asks gets your answer." />
            <UpfrontAnswers data={me} patch={patch} questions={upfront} />
          </> : <NeedResume go={() => setStep("resume")} />)}
          {step === "prefs" && <PrefsStep />}
          {step === "platforms" && <PlatformsStep />}
          {step === "gmail" && <GmailStep />}
          {step === "browser" && <BrowserStep />}
          {step === "done" && <DoneStep finish={finish} />}

          <div className="mt-10 flex items-center gap-3 border-t border-line pt-6">
            {i > 0 && <Button variant="ghost" icon={<ArrowLeft className="size-4" />} onClick={back}>Back</Button>}
            <div className="flex-1" />
            {dirty && <span className="text-[12px] text-faint">Saved when you continue</span>}
            {step === "done" ? null : (
              <Button variant="primary" size="lg" onClick={next}>
                {step === "welcome" ? "Let's set it up" : step === "gmail" && !done("gmail") ? "Skip for now" : "Continue"}
                <ArrowRight className="size-4" />
              </Button>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}

function Title({ t, s }: { t: string; s: string }) {
  const parts = t.split(/(\*[^*]+\*)/);
  return (
    <div className="mb-7">
      <h1 className="serif text-[38px] font-medium leading-[1.08]">
        {parts.map((p, n) => p.startsWith("*") ? <em key={n} className="font-normal italic">{p.slice(1, -1)}</em> : p)}
      </h1>
      <p className="mt-2.5 text-[15px] leading-relaxed text-dim">{s}</p>
    </div>
  );
}

function NeedResume({ go }: { go: () => void }) {
  return <Notice tone="warn" action={<Button size="sm" onClick={go}>Add resume</Button>}>Add your resume first: this step starts from it.</Notice>;
}

function Welcome() {
  return (
    <>
      <Title t="Let JobForge *apply for you.*"
        s="It finds jobs that fit your resume, fills each application in its own Chrome window, and sends only when you say so. Setup takes about five minutes." />
      <div className="grid gap-3 sm:grid-cols-3">
        {[
          ["bg-tint-violet", <Bot key="a" className="size-5 text-brand" />, "An AI key", "Gemini's is free. JobForge uses it to rank jobs and read forms."],
          ["bg-tint-blue", <FileText key="b" className="size-5 text-[#3b74d8]" />, "Your resume", "A PDF. Read once for your experience, skills and the roles to look for."],
          ["bg-tint-green", <Globe key="c" className="size-5 text-ok" />, "Google Chrome", "JobForge applies in its own window, apart from your everyday browser."],
        ].map(([bg, icon, t, d]) => (
          <div key={t as string} className={cx("rounded-2xl border border-line p-5", bg as string)}>
            {icon}
            <div className="mt-3 text-[14px] font-semibold">{t}</div>
            <p className="mt-1 text-[12.5px] leading-relaxed text-dim">{d}</p>
          </div>
        ))}
      </div>
      <div className="mt-6 rounded-2xl border border-line bg-panel p-5 text-[13px] leading-relaxed text-dim">
        <b className="text-ink">How it stays safe:</b> it never guesses your salary, birth date or ID numbers (it asks you once),
        never claims a skill you don't have, tries everything in Dry run first if you like, and in Review mode waits for your Send.
      </div>
    </>
  );
}

function AiStep() {
  const { data: s, refetch } = useSettings();
  const toast = useToast();
  const [provider, setProvider] = useState("gemini");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [ok, setOk] = useState<string | null>(null);
  useEffect(() => { if (s?.settings.provider) setProvider(s.settings.provider); }, [s?.settings.provider]);
  const spec = s?.providers.find((p) => p.name === provider);

  const test = async () => {
    setBusy(true);
    setOk(null);
    try {
      if (spec?.needs_key && key.trim()) await post("/api/settings/key", { provider, key });
      else await put("/api/settings", { provider });
      const r = await post<{ provider: string }>("/api/ai/test");
      setOk(r.provider);
      setKey("");
      refetch();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Title t="Pick the *brain.*" s="JobForge sends a job's text or a form's questions to this AI, never your passwords. You can change it any time in Settings." />
      <div className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {(s?.providers ?? []).map((p) => (
          <button key={p.name} onClick={() => { setProvider(p.name); setOk(null); }} aria-pressed={provider === p.name}
            className={cx("relative cursor-pointer rounded-xl border p-3 text-left transition",
              provider === p.name ? "border-ink bg-white shadow-[0_0_0_1px_var(--color-ink)]" : "border-line bg-panel hover:border-line-2")}>
            <div className="text-[13.5px] font-semibold capitalize">{p.name}</div>
            <div className="mt-0.5 text-[11.5px] text-faint">{p.name === "gemini" ? "Free · recommended" : p.name === "groq" ? "Free tier" : p.name === "ollama" ? "On your laptop" : "Paid"}</div>
            {(p.key_set || !p.needs_key) && p.name === s?.settings.provider && <Check className="absolute right-2 top-2 size-4 text-ok" />}
          </button>
        ))}
      </div>
      <div className="rounded-2xl border border-line bg-panel p-5">
        <p className="mb-4 text-[13px] text-dim">{KEY_LINKS[provider]?.note}</p>
        {spec?.needs_key ? (
          <Labeled label="API key" hint={spec.key_set ? `A key is saved (${spec.key_hint}). Paste a new one to replace it, or just test it.` : "Kept on this computer only, never shown again."}>
            <div className="flex gap-2">
              <Input type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder="Paste your key" />
              <Button icon={<ExternalLink className="size-4" />} onClick={() => openExternal(KEY_LINKS[provider].url)}>Get a key</Button>
            </div>
          </Labeled>
        ) : (
          <Button icon={<ExternalLink className="size-4" />} onClick={() => openExternal(KEY_LINKS.ollama.url)}>Install Ollama</Button>
        )}
        <div className="mt-4 flex items-center gap-3">
          <Button variant="primary" loading={busy} disabled={!!spec?.needs_key && !key.trim() && !spec.key_set} onClick={test}
            icon={<KeyRound className="size-4" />}>Save & test</Button>
          {ok && <span className="flex items-center gap-1.5 text-[13px] font-semibold text-ok"><Check className="size-4" />Working ({ok})</span>}
        </div>
      </div>
    </>
  );
}

function ResumeStep({ onRead }: { onRead: () => void }) {
  const { data: ov } = useOverview();
  const live = useLive();
  const toast = useToast();
  const file = useRef<HTMLInputElement>(null);
  const task = live.tasks.resume ?? ov?.tasks.resume;
  const reading = !!task?.running;
  const seen = useRef(task?.finished ?? null);
  useEffect(() => {
    if (task && !task.running && task.finished && task.finished !== seen.current) {
      seen.current = task.finished;
      if (!task.error) onRead();
    }
  }, [task, onRead]);

  const upload = async (f: File) => {
    const form = new FormData();
    form.append("file", f);
    try {
      await api("/api/tasks/resume", { method: "POST", body: form });
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const p = ov?.profile;

  return (
    <>
      <Title t="Your resume, *read once.*" s="A PDF. JobForge pulls out your experience, education, skills and the job titles to look for. You check everything on the next steps." />
      {!ov?.ai.ok && <div className="mb-4"><Notice tone="warn">Set up the AI provider first: it reads the resume.</Notice></div>}
      <input ref={file} type="file" accept="application/pdf" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
      <button disabled={reading || !ov?.ai.ok} onClick={() => file.current?.click()}
        onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) upload(f); }}
        className="flex w-full cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed border-line-2 bg-panel px-6 py-12 text-center transition hover:border-ink/40 hover:bg-white disabled:cursor-not-allowed disabled:opacity-60">
        {reading ? <Loader2 className="size-8 animate-spin text-brand" /> : <Upload className="size-8 text-dim" />}
        <div className="mt-3 text-[15px] font-semibold">{reading ? "Reading your resume…" : p ? "Replace resume" : "Drop your resume here, or click to choose"}</div>
        <div className="mt-1 text-[12.5px] text-faint">PDF only · about 20 seconds</div>
      </button>
      {task?.error && <div className="mt-4"><Notice tone="bad">{task.error}</Notice></div>}
      {p && !reading && (
        <div className="anim-rise mt-5 rounded-2xl border border-ok/25 bg-tint-green p-5">
          <div className="flex items-center gap-2 text-[13px] font-semibold text-ok"><Check className="size-4" />Read</div>
          <div className="serif mt-2 text-[24px]">{p.name}</div>
          <div className="text-[13px] text-dim">{p.title} · {p.years ?? "?"} years</div>
          <div className="mt-3 flex flex-wrap gap-1.5">{p.targets.map((t) => <span key={t} className="rounded-md bg-white/70 px-2 py-0.5 text-[12px] font-medium">{t}</span>)}</div>
        </div>
      )}
    </>
  );
}

function PrefsStep() {
  const { data: s } = useSettings();
  const { data: ov } = useOverview();
  const toast = useToast();
  const [titles, setTitles] = useState<string[] | null>(null);
  const [loc, setLoc] = useState<string | null>(null);
  const [score, setScore] = useState<string | null>(null);
  const [cap, setCap] = useState<string | null>(null);
  const [skip, setSkip] = useState<string[] | null>(null);
  const kept = useRef(false);
  const suggested = ov?.profile?.targets;
  useEffect(() => {  // the titles shown are the ones searched: keep them even if you change nothing
    if (kept.current || !s || s.settings.search_titles.length || s.settings.search_location || !suggested?.length) return;
    kept.current = true;
    put("/api/settings", { search_titles: suggested, search_location: "India" }).catch(() => {});
  }, [s, suggested]);
  if (!s) return <Loader2 className="size-5 animate-spin text-dim" />;
  const T = titles ?? (s.settings.search_titles.length ? s.settings.search_titles : ov?.profile?.targets ?? []);
  const L = loc ?? (s.settings.search_location || "India");
  const save = async (body: Record<string, unknown>) => {
    try { await put("/api/settings", body); } catch (e) { toast((e as Error).message, "bad"); }
  };
  return (
    <>
      <Title t="Which jobs *should it chase?*" s="Used when JobForge searches Naukri, LinkedIn and Indeed, and when it decides what's worth applying to." />
      <div className="space-y-5">
        <Labeled label="Job titles" hint="Started from your resume. Press Enter after each one.">
          <Chips values={T} placeholder="Java Developer, Backend Engineer…" onChange={(v) => { setTitles(v); save({ search_titles: v }); }} />
        </Labeled>
        <Labeled label="Where" hint="A city, a country, or Remote.">
          <Input value={L} onChange={(e) => setLoc(e.target.value)} onBlur={() => save({ search_location: L, search_titles: T })} />
        </Labeled>
        <div className="grid gap-4 sm:grid-cols-2">
          <Labeled label="Minimum fit score" hint="0–100. JobForge only applies to jobs scoring at least this.">
            <Input type="number" min={0} max={100} value={score ?? String(s.settings.min_score)} onChange={(e) => setScore(e.target.value)}
              onBlur={() => score && save({ min_score: Number(score) })} />
          </Labeled>
          <Labeled label="Most applications per day" hint="Auto mode stops here. Keeps your profile looking human.">
            <Input type="number" min={1} max={200} value={cap ?? String(s.settings.daily_cap)} onChange={(e) => setCap(e.target.value)}
              onBlur={() => cap && save({ daily_cap: Number(cap) })} />
          </Labeled>
        </div>
        <Labeled label="Never apply to these companies" hint="Your current employer, for one.">
          <Chips values={skip ?? s.settings.skip_companies} placeholder="Company name" onChange={(v) => { setSkip(v); save({ skip_companies: v }); }} />
        </Labeled>
      </div>
    </>
  );
}

function PlatformsStep() {
  const { data: s, refetch } = useSettings();
  const off = s?.settings.skip_platforms ?? [];
  const set = async (name: string, on: boolean) => {
    await put("/api/settings", { skip_platforms: on ? off.filter((p) => p !== name) : [...new Set([...off, name])] });
    refetch();
  };
  return (
    <>
      <Title t="Where should it *apply?*" s="Switch off any platform you don't want JobForge applying on. Jobs from it still show up in your list." />
      <div className="grid gap-x-8 sm:grid-cols-2">
        {(s?.popular_platforms ?? []).map((name) => (
          <div key={name} className="flex items-center justify-between border-b border-line py-3.5">
            <span className={cx("text-[14px] font-semibold", off.includes(name) && "text-faint line-through")}>{name}</span>
            <Switch checked={!off.includes(name)} label={`Apply on ${name}`} onChange={(v) => set(name, v)} />
          </div>
        ))}
      </div>
      <p className="mt-4 text-[12.5px] text-faint">LinkedIn Easy Apply and Indeed Apply aren't used: for those, JobForge follows the link to the company's own site.</p>
    </>
  );
}

function GmailStep() {
  const { data: s, refetch } = useSettings();
  const toast = useToast();
  const [address, setAddress] = useState("");
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const connect = async () => {
    setBusy(true);
    try {
      const r = await post<{ inbox: number }>("/api/settings/email", { address, app_password: pw });
      toast(`Gmail connected · ${r.inbox} emails in the inbox`, "ok");
      setPw("");
      refetch();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Title t="Let it read *verification codes.*" s="Workday and similar sites email a code when JobForge makes an account for you. With Gmail connected it reads the code itself. Optional: skip it if you won't use accounts." />
      {s?.mailbox ? (
        <Notice tone="ok"><Check className="mr-1.5 inline size-4" />Connected: {s.mailbox}</Notice>
      ) : (
        <div className="rounded-2xl border border-line bg-panel p-5">
          <ol className="mb-4 list-decimal space-y-1 pl-5 text-[13px] text-dim">
            <li>Turn on 2-Step Verification in your Google account (if it isn't already).</li>
            <li>Open App passwords, make one called “JobForge”, copy the 16 letters.</li>
          </ol>
          <Button className="mb-4" icon={<ExternalLink className="size-4" />} onClick={() => openExternal("https://myaccount.google.com/apppasswords")}>
            Open App passwords</Button>
          <div className="grid gap-3 sm:grid-cols-2">
            <Labeled label="Gmail address"><Input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="you@gmail.com" /></Labeled>
            <Labeled label="App password"><Input type="password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="xxxx xxxx xxxx xxxx" /></Labeled>
          </div>
          <Button className="mt-4" variant="primary" loading={busy} disabled={!address.includes("@") || pw.replace(/\s/g, "").length < 16}
            icon={<Mail className="size-4" />} onClick={connect}>Connect Gmail</Button>
          <p className="mt-3 text-[12px] text-faint">Read-only, inbox only. The app password is stored encrypted on this computer.</p>
        </div>
      )}
    </>
  );
}

function BrowserStep() {
  const { data: sys, refetch } = useSystem();
  const live = useLive();
  const { data: ov } = useOverview();
  const toast = useToast();
  const task = live.tasks.browser ?? ov?.tasks.browser;
  useEffect(() => { if (task && !task.running) refetch(); }, [task, refetch]);
  const b = sys?.browser;
  const install = async () => {
    try { await post("/api/browser/install"); } catch (e) { toast((e as Error).message, "bad"); }
  };
  return (
    <>
      <Title t="The window *it works in.*" s="JobForge applies in its own Chrome window with its own profile, so your everyday browser stays yours. Its tab glows while it works; press Pause to take over." />
      {!b ? <Loader2 className="size-5 animate-spin text-dim" /> : b.chrome ? (
        <Notice tone="ok"><Check className="mr-1.5 inline size-4" />Google Chrome found{b.chrome_path ? `: ${b.chrome_path}` : ""}</Notice>
      ) : b.chromium ? (
        <Notice tone="ok"><Check className="mr-1.5 inline size-4" />JobForge's own browser is installed. (Google Chrome works better with some sites.)</Notice>
      ) : (
        <div className="rounded-2xl border border-line bg-panel p-5">
          <p className="mb-4 text-[13px] text-dim">Google Chrome isn't installed on this {sys?.os === "Darwin" ? "Mac" : "computer"}. Install it (recommended), or let JobForge download its own browser.</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" icon={<ExternalLink className="size-4" />} onClick={() => openExternal("https://www.google.com/chrome/")}>Get Google Chrome</Button>
            <Button icon={<MonitorDown className="size-4" />} loading={task?.running} onClick={install}>Download JobForge's browser</Button>
            <Button variant="ghost" onClick={() => refetch()}>Check again</Button>
          </div>
          {task?.error && <div className="mt-3"><Notice tone="bad">{task.error}</Notice></div>}
        </div>
      )}
    </>
  );
}

function DoneStep({ finish }: { finish: () => Promise<void> }) {
  const { data: ob } = useOnboarding();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const s = ob?.steps;
  const missing = s ? ([["ai", "AI provider"], ["resume", "resume"], ["details", "contact details"]] as const).filter(([k]) => !s[k]) : [];
  const start = async (search: boolean) => {
    setBusy(true);
    try {
      if (search) await post("/api/tasks/search", {});
      await finish();
      if (search) toast("Searching for jobs: they appear under Jobs, then rank them", "ok");
    } catch (e) {
      toast((e as Error).message, "bad");
      setBusy(false);
    }
  };
  return (
    <>
      <Title t="All set. *Let's find you a job.*" s="Start with a Dry run: JobForge fills real forms and sends nothing, so you can see exactly what it would do." />
      {missing.length > 0 && <div className="mb-5"><Notice tone="warn">Still missing: {missing.map(([, l]) => l).join(", ")}. You can finish now and add them later.</Notice></div>}
      <div className="flex flex-wrap gap-3">
        <Button variant="primary" size="lg" loading={busy} icon={<Rocket className="size-4" />} onClick={() => start(true)} disabled={!s?.resume}>Find my first jobs</Button>
        <Button size="lg" onClick={() => start(false)}>Go to the dashboard</Button>
      </div>
    </>
  );
}
