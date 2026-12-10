import { CheckCircle2, CircleHelp, Trash2 } from "lucide-react";
import { useState } from "react";
import type { Go } from "../App";
import { Button, Card, Empty, Input, PageHeader, Spinner, useToast } from "../components/ui";
import { del, post } from "../lib/api";
import { ago } from "../lib/format";
import { useAction, useQuestions } from "../lib/hooks";

// Facts JobForge never guesses. Each answer is saved once and used on every form after.
const HINTS: [RegExp, string][] = [
  [/ctc|salary|compensation|pay/i, "e.g. 6 LPA, or a range like 6–8 LPA"],
  [/notice/i, "e.g. 30 days, or Immediate"],
  [/birth|dob/i, "DD/MM/YYYY"],
  [/relocat/i, "Yes / No"],
  [/passport|pan|aadhaar|ssn|national id/i, "Only if you're happy for it to go on forms"],
];

export function QuestionsPage({ go }: { go: Go }) {
  const { data, isLoading } = useQuestions();

  return (
    <>
      <PageHeader eyebrow="Never guessed" title="Only *you* can answer these."
        subtitle="JobForge never guesses these. Answer once and every future form uses it. When the last one is answered, the jobs that waited go back in the queue." />
      {isLoading ? <div className="grid h-48 place-items-center"><Spinner /></div> : !data?.length ? (
        <Card><Empty icon={<CheckCircle2 className="size-5 text-ok" />} title="All answered"
          action={<Button onClick={() => go("apply")}>Go to Apply</Button>}>
          New questions show up here when a form asks something JobForge can't know.</Empty></Card>
      ) : (
        <div className="space-y-3">
          {data.map((q) => <QuestionRow key={q.key} q={q} />)}
        </div>
      )}
    </>
  );
}

function QuestionRow({ q }: { q: { key: string; question: string; company: string | null; title: string | null; asked_at: string } }) {
  const [answer, setAnswer] = useState("");
  const toast = useToast();
  const save = useAction(() => post<{ requeued: number }>("/api/questions", { question: q.question, answer }),
    (r) => r.requeued ? `Saved · ${r.requeued} job${r.requeued > 1 ? "s" : ""} back in the queue` : "Saved");
  const dismiss = useAction(() => del(`/api/questions/${encodeURIComponent(q.key)}`), "Dismissed");
  const hint = HINTS.find(([re]) => re.test(q.question))?.[1] ?? "Your answer";

  return (
    <Card className="anim-rise">
      <div className="flex items-start gap-4">
        <div className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl bg-tint-yellow text-warn"><CircleHelp className="size-[18px]" /></div>
        <div className="min-w-0 flex-1">
          <div className="text-[15px] font-medium" data-selectable>{q.question}</div>
          <div className="mt-0.5 text-[12.5px] text-faint">
            {q.company ? `Asked by ${q.company}${q.title ? ` (${q.title})` : ""}` : "Asked up front"} · {ago(q.asked_at)}
          </div>
          <form className="mt-3 flex gap-2" onSubmit={(e) => {
            e.preventDefault();
            if (!answer.trim()) return toast("Type an answer first", "warn");
            save.mutate(undefined);
          }}>
            <Input value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder={hint} className="flex-1" />
            <Button type="submit" variant="primary" loading={save.isPending}>Save</Button>
            <Button variant="ghost" aria-label="Dismiss" title="Dismiss: it will be asked again if a form needs it"
              onClick={() => dismiss.mutate(undefined)}><Trash2 className="size-4" /></Button>
          </form>
        </div>
      </div>
    </Card>
  );
}
