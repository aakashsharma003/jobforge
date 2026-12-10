// Your details and answers, edited in the app (saved to my_info.yaml by the backend). Used by onboarding and Profile.

import { Plus, Trash2, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import type { Job_, MeData, School } from "../lib/types";
import { Button, Input, Labeled, cx } from "./ui";

export type Patch = (fn: (d: MeData) => MeData) => void;

const PERSONAL: [string, string, string][] = [
  ["first_name", "First name", ""], ["last_name", "Last name", ""], ["email", "Email", "you@example.com"],
  ["phone", "Phone", "+91 98765 43210"], ["linkedin", "LinkedIn", "https://linkedin.com/in/…"],
  ["github", "GitHub", "https://github.com/…"], ["website", "Website / portfolio", "https://…"],
];
const ADDRESS: [string, string][] = [
  ["line_1", "Address line 1"], ["line_2", "Address line 2"], ["city", "City"], ["state", "State"],
  ["postal_code", "PIN / postal code"], ["country", "Country"],
];

export function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="mb-7">
      <div className="eyebrow mb-1">{title}</div>
      {hint && <p className="mb-3 text-[12.5px] text-faint">{hint}</p>}
      {!hint && <div className="mb-3" />}
      {children}
    </section>
  );
}

export const REQUIRED_PERSONAL = ["first_name", "last_name", "email", "phone"];

/** Contact fields; `keys` limits which (the required ones in setup, all of them in Profile). */
export function PersonalFields({ data, patch, keys, errors }:
  { data: MeData; patch: Patch; keys?: string[]; errors?: Record<string, string> }) {
  const set = (k: string, v: string) => patch((d) => ({ ...d, personal: { ...d.personal, [k]: v } }));
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {PERSONAL.filter(([k]) => !keys || keys.includes(k)).map(([k, label, ph]) => (
        <Labeled key={k} hint={errors?.[k] && <span className="text-bad">{errors[k]}</span>}
          label={<>{label}{REQUIRED_PERSONAL.includes(k) && <span className="text-accent"> *</span>}</>}>
          <Input value={data.personal[k] ?? ""} placeholder={ph} onChange={(e) => set(k, e.target.value)}
            type={k === "email" ? "email" : k === "phone" ? "tel" : "text"} aria-invalid={!!errors?.[k]} />
        </Labeled>
      ))}
    </div>
  );
}

export function AddressFields({ data, patch }: { data: MeData; patch: Patch }) {
  const set = (k: string, v: string) => patch((d) => ({ ...d, address: { ...d.address, [k]: v } }));
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {ADDRESS.map(([k, label]) => (
        <Labeled key={k} label={label}><Input value={data.address[k] ?? ""} onChange={(e) => set(k, e.target.value)} /></Labeled>
      ))}
    </div>
  );
}

function Rows<T>({ items, empty, render, add, remove }:
  { items: T[]; empty: T; render: (item: T, index: number) => ReactNode; add: (v: T) => void; remove: (i: number) => void }) {
  return <>{items.map((it, i) => (
    <div key={i} className="relative mb-3 rounded-xl border border-line bg-well p-4 pr-12">
      {render(it, i)}
      <button aria-label="Remove" onClick={() => remove(i)}
        className="absolute right-3 top-3 cursor-pointer rounded-md p-1.5 text-faint hover:bg-tint-rose hover:text-bad"><Trash2 className="size-4" /></button>
    </div>
  ))}
  <Button size="sm" icon={<Plus className="size-3.5" />} onClick={() => add(empty)}>Add</Button></>;
}

export function ExperienceEditor({ data, patch }: { data: MeData; patch: Patch }) {
  const setAt = (i: number, k: keyof Job_, v: string) =>
    patch((d) => ({ ...d, work_experience: d.work_experience.map((j, n) => (n === i ? { ...j, [k]: v } : j)) }));
  return (
    <Rows items={data.work_experience} empty={{ title: "", company: "", location: "", start: "", end: "" }}
      add={(v) => patch((d) => ({ ...d, work_experience: [...d.work_experience, v] }))}
      remove={(i) => patch((d) => ({ ...d, work_experience: d.work_experience.filter((_, n) => n !== i) }))}
      render={(j, i) => {
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            <Labeled label="Job title"><Input value={j.title} onChange={(e) => setAt(i, "title", e.target.value)} /></Labeled>
            <Labeled label="Company"><Input value={j.company} onChange={(e) => setAt(i, "company", e.target.value)} /></Labeled>
            <Labeled label="Location"><Input value={j.location} onChange={(e) => setAt(i, "location", e.target.value)} /></Labeled>
            <div className="grid grid-cols-2 gap-3">
              <Labeled label="From (MM/YYYY)"><Input value={j.start} placeholder="07/2024" onChange={(e) => setAt(i, "start", e.target.value)} /></Labeled>
              <Labeled label="To"><Input value={j.end} placeholder="Present" onChange={(e) => setAt(i, "end", e.target.value)} /></Labeled>
            </div>
          </div>
        );
      }} />
  );
}

export function EducationEditor({ data, patch }: { data: MeData; patch: Patch }) {
  const setAt = (i: number, k: keyof School, v: string) =>
    patch((d) => ({ ...d, education: d.education.map((e, n) => (n === i ? { ...e, [k]: v } : e)) }));
  return (
    <Rows items={data.education} empty={{ school: "", degree: "", field: "", start: "", end: "", grade: "", also_known_as: [] }}
      add={(v) => patch((d) => ({ ...d, education: [...d.education, v] }))}
      remove={(i) => patch((d) => ({ ...d, education: d.education.filter((_, n) => n !== i) }))}
      render={(e, i) => {
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            <Labeled label="School / university"><Input value={e.school} onChange={(x) => setAt(i, "school", x.target.value)} /></Labeled>
            <Labeled label="Degree"><Input value={e.degree} placeholder="B.Tech" onChange={(x) => setAt(i, "degree", x.target.value)} /></Labeled>
            <Labeled label="Field of study"><Input value={e.field} placeholder="Computer Science" onChange={(x) => setAt(i, "field", x.target.value)} /></Labeled>
            <div className="grid grid-cols-3 gap-3">
              <Labeled label="From"><Input value={e.start} placeholder="2019" onChange={(x) => setAt(i, "start", x.target.value)} /></Labeled>
              <Labeled label="To"><Input value={e.end} placeholder="2023" onChange={(x) => setAt(i, "end", x.target.value)} /></Labeled>
              <Labeled label="Grade"><Input value={e.grade} placeholder="8.1 CGPA" onChange={(x) => setAt(i, "grade", x.target.value)} /></Labeled>
            </div>
          </div>
        );
      }} />
  );
}

export function Chips({ values, onChange, placeholder }: { values: string[]; onChange: (v: string[]) => void; placeholder: string }) {
  const [text, setText] = useState("");
  const add = () => {
    const parts = text.split(",").map((t) => t.trim()).filter(Boolean);
    if (parts.length) onChange([...new Set([...values, ...parts])]);
    setText("");
  };
  return (
    <div className="rounded-[10px] border border-line bg-white p-2">
      <div className="flex flex-wrap gap-1.5">
        {values.map((v) => (
          <span key={v} className="inline-flex items-center gap-1 rounded-md bg-panel-2 py-1 pl-2 pr-1 text-[12.5px] font-medium">
            {v}
            <button aria-label={`Remove ${v}`} onClick={() => onChange(values.filter((x) => x !== v))}
              className="cursor-pointer rounded p-0.5 text-faint hover:bg-line hover:text-ink"><X className="size-3" /></button>
          </span>
        ))}
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={values.length ? "Add more…" : placeholder}
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); } else if (e.key === "Backspace" && !text && values.length) onChange(values.slice(0, -1)); }}
          onBlur={add} className="min-w-[160px] flex-1 bg-transparent px-1.5 py-1 text-sm outline-none placeholder:text-faint" />
      </div>
    </div>
  );
}

// The questions every application asks: shown as proper inputs instead of free text.
const YES_NO = ["Yes", "No"];
const UPFRONT: Record<string, { label: string; kind: "text" | "choice" | "date"; options?: string[]; hint?: string }> = {
  "Current CTC (annual)": { label: "Current salary (CTC, per year)", kind: "text", hint: "e.g. 4.5 LPA · write 0 if you're a fresher" },
  "Expected CTC (annual)": { label: "Expected salary (CTC, per year)", kind: "text", hint: "e.g. 7 LPA, or a range like 6–8 LPA" },
  "Notice period": { label: "Notice period", kind: "choice", options: ["Immediate", "15 days", "30 days", "60 days", "90 days"] },
  "Are you willing to relocate?": { label: "Willing to relocate?", kind: "choice", options: YES_NO },
  "Are you legally authorized to work in this country?": { label: "Allowed to work in the country you apply in?", kind: "choice", options: YES_NO },
  "Will you require visa sponsorship?": { label: "Need visa sponsorship?", kind: "choice", options: YES_NO },
  "Date of birth": { label: "Date of birth", kind: "date", hint: "Only used when a form asks for it" },
  "Gender": { label: "Gender", kind: "choice", options: ["Male", "Female", "Non-binary", "Prefer not to say"] },
};

const toIso = (dmy: string) => { const m = dmy.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$/); return m ? `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}` : ""; };
const toDmy = (iso: string) => { const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})$/); return m ? `${m[3]}/${m[2]}/${m[1]}` : ""; };

/** One question, with the right control for it: choices as buttons, dates as a date picker, the rest as text. */
export function AnswerField({ question, value, onChange, autoFocus }:
  { question: string; value: string; onChange: (v: string) => void; autoFocus?: boolean }) {
  const spec = UPFRONT[question] ?? { label: question, kind: "text" as const };
  return (
    <Labeled label={spec.label} hint={spec.hint}>
      {spec.kind === "date" ? (
        <Input type="date" value={toIso(value)} onChange={(e) => onChange(toDmy(e.target.value))} />
      ) : spec.kind === "choice" ? (
        <div className="flex flex-wrap gap-1.5">
          {spec.options!.map((o) => (
            <button key={o} type="button" onClick={() => onChange(value === o ? "" : o)} aria-pressed={value === o}
              className={cx("h-9 cursor-pointer rounded-[10px] border px-3 text-[13px] font-semibold transition",
                value === o ? "border-ink bg-ink text-bg" : "border-line bg-white text-dim hover:border-line-2 hover:text-ink")}>{o}</button>
          ))}
        </div>
      ) : <Input autoFocus={autoFocus} value={value} onChange={(e) => onChange(e.target.value)} />}
    </Labeled>
  );
}

export function UpfrontAnswers({ data, patch, questions }: { data: MeData; patch: Patch; questions: string[] }) {
  const set = (q: string, v: string) => patch((d) => ({ ...d, answers: { ...d.answers, [q]: v } }));
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {questions.map((q) => <AnswerField key={q} question={q} value={data.answers[q] ?? ""} onChange={(v) => set(q, v)} />)}
    </div>
  );
}

/** Every other saved answer from my_info, editable as question/answer pairs. */
export function OtherAnswers({ data, patch, skip }: { data: MeData; patch: Patch; skip: string[] }) {
  const entries = Object.entries(data.answers).filter(([q]) => !skip.includes(q));
  const [q, setQ] = useState("");
  const [a, setA] = useState("");
  const set = (question: string, answer: string | null) => patch((d) => {
    const answers = { ...d.answers };
    if (answer === null) delete answers[question]; else answers[question] = answer;
    return { ...d, answers };
  });
  return (
    <div>
      <div className="max-h-[360px] space-y-2 overflow-auto pr-1">
        {entries.map(([question, answer]) => (
          <div key={question} className="flex items-start gap-3 rounded-xl border border-line bg-well p-3">
            <div className="min-w-0 flex-1">
              <div className="mb-1.5 text-[12.5px] text-dim">{question}</div>
              <Input value={answer} onChange={(e) => set(question, e.target.value)} />
            </div>
            <button aria-label="Remove" onClick={() => set(question, null)}
              className="mt-0.5 cursor-pointer rounded-md p-1.5 text-faint hover:bg-tint-rose hover:text-bad"><Trash2 className="size-4" /></button>
          </div>
        ))}
        {entries.length === 0 && <p className="text-[13px] text-faint">None yet. JobForge adds questions here as forms ask them.</p>}
      </div>
      <div className="mt-3 flex gap-2">
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Question, as forms ask it" className="flex-[2]" />
        <Input value={a} onChange={(e) => setA(e.target.value)} placeholder="Your answer" className="flex-1" />
        <Button icon={<Plus className="size-4" />} disabled={!q.trim() || !a.trim()}
          onClick={() => { set(q.trim(), a.trim()); setQ(""); setA(""); }}>Add</Button>
      </div>
    </div>
  );
}
