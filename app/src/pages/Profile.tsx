import { FileText, Pencil, Plus, Search, Trash2, Upload } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Go } from "../App";
import { Badge, Button, Card, Drawer, Empty, Input, Labeled, Modal, Notice, PageHeader, Segmented, Spinner, Textarea, useToast } from "../components/ui";
import { api, del, put } from "../lib/api";
import { ago } from "../lib/format";
import { useAction, useAnswers, useMe, useOverview, useProfile } from "../lib/hooks";
import type { MeData } from "../lib/types";
import {
  AddressFields, Chips, EducationEditor, ExperienceEditor, OtherAnswers, PersonalFields, Section, UpfrontAnswers,
} from "../components/DetailsForm";
import { useLive } from "../lib/live";
import type { Answer } from "../lib/types";

export function ProfilePage({ go }: { go: Go }) {
  const { data, isLoading } = useProfile();
  const { data: ov } = useOverview();
  const live = useLive();
  const toast = useToast();
  const file = useRef<HTMLInputElement>(null);
  const importing = live.tasks.resume?.running || ov?.tasks.resume?.running;
  const [editing, setEditing] = useState(false);

  const upload = async (f: File) => {
    const form = new FormData();
    form.append("file", f);
    try {
      await api("/api/tasks/resume", { method: "POST", body: form });
      toast("Reading your resume…");
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  const p = (data?.profile ?? {}) as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  return (
    <>
      <PageHeader eyebrow="You" title="Profile & *answers.*" subtitle="What JobForge knows about you, and the answers it reuses on every form."
        actions={<>
          <input ref={file} type="file" accept="application/pdf" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          <Button icon={<Pencil className="size-4" />} disabled={!data?.profile} onClick={() => setEditing(true)}>Edit my details</Button>
          <Button variant={data?.profile ? "secondary" : "primary"} icon={<Upload className="size-4" />} loading={importing}
            disabled={!ov?.ai.ok} onClick={() => file.current?.click()}>{data?.profile ? "Replace resume" : "Add resume (PDF)"}</Button>
        </>} />
      {!ov?.ai.ok && <div className="mb-4"><Notice tone="warn" action={<Button size="sm" onClick={() => go("settings")}>Set up AI</Button>}>
        Reading a resume needs an AI provider.</Notice></div>}
      {data?.info_error && <div className="mb-4"><Notice tone="bad">my_info.yaml: {data.info_error}</Notice></div>}

      {isLoading ? <div className="grid h-40 place-items-center"><Spinner /></div> : !data?.profile ? (
        <Card><Empty icon={<FileText className="size-5" />} title="No resume yet">
          Add your resume as a PDF. JobForge reads it once for your skills, experience and the jobs to look for.</Empty></Card>
      ) : (
        <div className="mb-6 grid gap-5 lg:grid-cols-[1fr_1.4fr]">
          <Card title="You">
            <div className="text-[18px] font-semibold">{p.first_name} {p.last_name}</div>
            <div className="text-dim">{p.current_title} · {p.total_years_experience ?? "?"} yrs</div>
            <dl className="mt-4 space-y-2 text-[13px]" data-selectable>
              {[["Email", p.email], ["Phone", p.phone], ["City", p.city ?? p.location], ["LinkedIn", p.linkedin], ["GitHub", p.github]]
                .filter(([, v]) => v).map(([k, v]) => (
                  <div key={k as string} className="flex gap-3"><dt className="w-20 shrink-0 text-faint">{k}</dt><dd className="min-w-0 break-words">{String(v)}</dd></div>
                ))}
            </dl>
            <div className="mt-4 truncate text-[12px] text-faint" title={data.resume}>Resume: {data.resume}</div>
          </Card>
          <Card title="Skills and targets">
            <div className="mb-4 flex flex-wrap gap-1.5">
              {(p.target_titles ?? []).map((t: string) => <Badge key={t} tone="brand">{t}</Badge>)}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(p.skills ?? []).slice(0, 60).map((s: string) => <Badge key={s}>{s}</Badge>)}
            </div>
          </Card>
        </div>
      )}
      <AnswerBank />
      <DetailsDrawer open={editing} onClose={() => setEditing(false)} />
    </>
  );
}

const SOURCE_TONE: Record<string, "ok" | "brand" | "warn" | "neutral"> = { user: "ok", my_info: "ok", profile: "brand", form: "neutral", ai: "warn" };

function AnswerBank() {
  const { data, isLoading } = useAnswers();
  const [q, setQ] = useState("");
  const [src, setSrc] = useState("all");
  const [editing, setEditing] = useState<Partial<Answer> | null>(null);
  const remove = useAction((key: string) => del(`/api/answers/${encodeURIComponent(key)}`), "Removed");

  const list = useMemo(() => (data ?? []).filter((a) =>
    (src === "all" || (src === "ai" ? a.source === "ai" : a.source !== "ai")) &&
    (!q || `${a.question} ${a.answer}`.toLowerCase().includes(q.toLowerCase()))), [data, q, src]);
  const aiCount = data?.filter((a) => a.source === "ai").length ?? 0;

  return (
    <Card title={`Answer bank · ${data?.length ?? 0}`} pad={false}
      action={<Button size="sm" icon={<Plus className="size-3.5" />} onClick={() => setEditing({ question: "", answer: "" })}>Add</Button>}>
      <div className="flex flex-wrap items-center gap-3 px-5 pb-3 pt-3">
        <div className="relative min-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-faint" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search questions and answers" className="pl-9" />
        </div>
        <Segmented value={src} onChange={setSrc} options={[{ value: "all", label: "All" }, { value: "mine", label: "Yours" },
          { value: "ai", label: `Worked out by AI (${aiCount})` }]} />
      </div>
      {isLoading ? <div className="grid h-32 place-items-center"><Spinner /></div> : list.length === 0 ? (
        <Empty title="No answers match" />
      ) : (
        <div className="max-h-[560px] divide-y divide-line/60 overflow-auto border-t border-line">
          {list.map((a) => (
            <div key={a.key} className="group flex items-start gap-4 px-5 py-3 hover:bg-well">
              <div className="min-w-0 flex-1">
                <div className="text-[13px] text-dim" data-selectable>{a.question}</div>
                <div className="mt-0.5 break-words text-[13.5px]" data-selectable>{a.answer}</div>
              </div>
              <Badge tone={SOURCE_TONE[a.source] ?? "neutral"}>{a.source === "ai" ? "AI" : a.source.replace("_", " ")}</Badge>
              <span className="w-16 text-right text-[12px] text-faint">{ago(a.updated_at)}</span>
              <div className="flex opacity-0 transition group-hover:opacity-100 group-focus-within:opacity-100">
                <button aria-label="Edit" onClick={() => setEditing(a)} className="cursor-pointer rounded-md p-1.5 text-dim hover:bg-panel-2 hover:text-ink"><Pencil className="size-3.5" /></button>
                <button aria-label="Remove" onClick={() => remove.mutate(a.key)} className="cursor-pointer rounded-md p-1.5 text-dim hover:bg-tint-rose hover:text-bad"><Trash2 className="size-3.5" /></button>
              </div>
            </div>
          ))}
        </div>
      )}
      <EditAnswer value={editing} onClose={() => setEditing(null)} />
    </Card>
  );
}

function EditAnswer({ value, onClose }: { value: Partial<Answer> | null; onClose: () => void }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [seen, setSeen] = useState<Partial<Answer> | null>(null);
  if (value !== seen) {  // a new answer opened: start from its text
    setSeen(value);
    setQuestion(value?.question ?? "");
    setAnswer(value?.answer ?? "");
  }
  const save = useAction(() => put("/api/answers", { question, answer }), "Saved");
  return (
    <Modal open={!!value} onClose={onClose} title={value?.key ? "Edit answer" : "Add an answer"}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={save.isPending} disabled={!question.trim() || !answer.trim()}
          onClick={() => save.mutate(undefined, { onSuccess: onClose })}>Save</Button></>}>
      <div className="space-y-4">
        <Labeled label="Question" hint="As forms ask it. Similar wordings find this answer too.">
          <Input value={question} disabled={!!value?.key} onChange={(e) => setQuestion(e.target.value)} />
        </Labeled>
        <Labeled label="Answer"><Textarea rows={4} value={answer} onChange={(e) => setAnswer(e.target.value)} /></Labeled>
      </div>
    </Modal>
  );
}

function DetailsDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { data, refetch } = useMe();
  const toast = useToast();
  const [me, setMe] = useState<MeData | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {  // each opening starts from the saved file, not from an edit you cancelled
    if (open) { setMe(null); refetch(); }
  }, [open, refetch]);
  const d = me ?? data?.data ?? null;
  const patch = (fn: (x: MeData) => MeData) => setMe((cur) => fn(cur ?? data!.data));
  const save = async () => {
    if (!me) return onClose();
    setBusy(true);
    try {
      await put("/api/me", me);
      toast("Saved: every form uses it from now on", "ok");
      onClose();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer open={open} onClose={onClose}
      title={<div><div className="eyebrow">Your details</div><div className="serif mt-1 text-[24px]">Everything forms ask</div></div>}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={busy} disabled={!me} onClick={save}>Save</Button></>}>
      {!d ? <div className="grid h-40 place-items-center"><Spinner /></div> : <>
        <Section title="Contact"><PersonalFields data={d} patch={patch} /></Section>
        <Section title="Address"><AddressFields data={d} patch={patch} /></Section>
        <Section title="Only you know" hint="Never guessed: every form that asks gets these."><UpfrontAnswers data={d} patch={patch} questions={data?.upfront ?? []} /></Section>
        <Section title="Work experience"><ExperienceEditor data={d} patch={patch} /></Section>
        <Section title="Education"><EducationEditor data={d} patch={patch} /></Section>
        <Section title="Skills"><Chips values={d.skills} placeholder="Add a skill" onChange={(v) => patch((x) => ({ ...x, skills: v }))} /></Section>
        <Section title="Other answers" hint="Questions forms asked before, with your answers."><OtherAnswers data={d} patch={patch} skip={data?.upfront ?? []} /></Section>
        {data?.path && <p className="text-[11.5px] text-faint">Saved in {data.path}</p>}
      </>}
    </Drawer>
  );
}
