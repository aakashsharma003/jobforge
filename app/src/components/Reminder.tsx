// Each time the app opens: what's still missing that only you can give (open questions, required contact details).
// Answer right here, or later. It never blocks the app.

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, post, put } from "../lib/api";
import { useOnboarding, useQuestions } from "../lib/hooks";
import type { MeResponse } from "../lib/types";
import { AnswerField } from "./DetailsForm";
import { Button, Input, Labeled, Modal, useToast } from "./ui";

const SEEN = "jobforge.reminded"; // once per launch: sessionStorage starts empty with every new window
const DETAIL_KEYS: Record<string, string> = { "First name": "first_name", "Last name": "last_name", Email: "email", Phone: "phone" };

export function Reminder({ go }: { go: (page: "questions") => void }) {
  const { data: ob } = useOnboarding();
  const { data: questions } = useQuestions();
  const [open, setOpen] = useState(false);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [details, setDetails] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();

  const missing = ob?.missing_details ?? [];
  const open_ = questions ?? [];
  const unique = open_.filter((q, i) => open_.findIndex((x) => x.key === q.key) === i);

  useEffect(() => {
    if (!ob?.done || questions === undefined || sessionStorage.getItem(SEEN)) return;
    sessionStorage.setItem(SEEN, "1");
    if (missing.length || unique.length) setOpen(true);
  }, [ob, questions, missing.length, unique.length]);

  const filled = Object.values(answers).filter((v) => v.trim()).length + Object.values(details).filter((v) => v.trim()).length;

  const save = async () => {
    setBusy(true);
    try {
      const given = Object.entries(details).filter(([, v]) => v.trim());
      if (given.length) {
        const me = await api<MeResponse>("/api/me");
        const personal = { ...me.data.personal };
        for (const [label, v] of given) personal[DETAIL_KEYS[label]] = v.trim();
        await put("/api/me", { ...me.data, personal });
      }
      for (const q of unique) {
        const a = answers[q.key]?.trim();
        if (a) await post("/api/questions", { question: q.question, answer: a });
      }
      toast(`Saved ${filled} answer${filled === 1 ? "" : "s"}: forms that ask get them now`, "ok");
      qc.invalidateQueries();
      setOpen(false);
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  const total = missing.length + unique.length;
  return (
    <Modal open={open} onClose={() => setOpen(false)} wide
      title={<>{total} thing{total === 1 ? "" : "s"} <em className="italic">only you</em> can answer</>}
      footer={<>
        {unique.length > 6 && <Button variant="ghost" onClick={() => { setOpen(false); go("questions"); }}>Open Questions page</Button>}
        <div className="flex-1" />
        <Button variant="ghost" onClick={() => setOpen(false)}>Remind me next time</Button>
        <Button variant="primary" loading={busy} disabled={!filled} onClick={save}>Save{filled ? ` ${filled}` : ""}</Button>
      </>}>
      <p className="mb-5 text-[13.5px] leading-relaxed text-dim">
        JobForge never guesses these.
        {ob?.jobs_waiting ? <> <b className="text-ink">{ob.jobs_waiting} job{ob.jobs_waiting === 1 ? " is" : "s are"} waiting</b> on them.</> : null}
        {" "}Answer what you can; you'll see the rest next time you open the app.
      </p>
      {missing.length > 0 && (
        <section className="mb-6">
          <div className="eyebrow mb-3">Your contact details</div>
          <div className="grid gap-3 sm:grid-cols-2">
            {missing.map((label) => (
              <Labeled key={label} label={label}>
                <Input value={details[label] ?? ""} onChange={(e) => setDetails((d) => ({ ...d, [label]: e.target.value }))}
                  type={label === "Email" ? "email" : label === "Phone" ? "tel" : "text"} />
              </Labeled>
            ))}
          </div>
        </section>
      )}
      {unique.length > 0 && (
        <section>
          <div className="eyebrow mb-3">Questions forms asked</div>
          <div className="grid gap-4 sm:grid-cols-2">
            {unique.map((q) => (
              <div key={q.key}>
                <AnswerField question={q.question} value={answers[q.key] ?? ""}
                  onChange={(v) => setAnswers((a) => ({ ...a, [q.key]: v }))} />
                {q.company && <div className="mt-1 text-[11.5px] text-faint">Asked by {q.company}</div>}
              </div>
            ))}
          </div>
        </section>
      )}
    </Modal>
  );
}
