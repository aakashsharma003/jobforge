// An application filled and waiting for your decision. Shown over every screen: the run is paused on it.

import { Check, ExternalLink, SkipForward } from "lucide-react";
import { useState } from "react";
import { fileUrl, openExternal, post } from "../lib/api";
import { useLive } from "../lib/live";
import { Badge, Button, Modal, useToast } from "./ui";

export function ReviewDialog() {
  const { review } = useLive();
  const toast = useToast();
  const [busy, setBusy] = useState<"send" | "skip" | null>(null);
  const [zoom, setZoom] = useState(false);
  if (!review) return null;

  const decide = async (send: boolean) => {
    setBusy(send ? "send" : "skip");
    try {
      await post("/api/apply/review", { send });
      toast(send ? "Sending the application…" : "Skipped", send ? "ok" : "neutral");
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(null);
    }
  };

  const shot = fileUrl(review.screenshot);
  const inferred = review.answers.filter((a) => a.inferred || a.source === "ai");

  return (
    <Modal open wide dismissable={false} onClose={() => {}}
      title={<span className="flex items-center gap-2">Ready to send <Badge tone="warn" dot>waiting for you</Badge></span>}
      footer={<>
        {review.job.url && (
          <Button variant="ghost" icon={<ExternalLink className="size-4" />} onClick={() => openExternal(review.job.url!)}>
            Job page
          </Button>
        )}
        <div className="flex-1" />
        <Button variant="secondary" size="lg" loading={busy === "skip"} disabled={!!busy} icon={<SkipForward className="size-4" />}
          onClick={() => decide(false)}>Skip</Button>
        <Button variant="ok" size="lg" loading={busy === "send"} disabled={!!busy} icon={<Check className="size-4" />}
          onClick={() => decide(true)}>Send application</Button>
      </>}>
      <div className="grid gap-5 lg:grid-cols-[1.1fr_1fr]">
        <div>
          <div className="text-[17px] font-semibold">{review.job.title}</div>
          <div className="mb-4 text-dim">{review.job.company} {review.job.location ? `· ${review.job.location}` : ""}</div>
          {shot ? (
            <button onClick={() => setZoom(true)} className="block w-full cursor-zoom-in overflow-hidden rounded-xl border border-line">
              <img src={shot} alt="The filled form" className="max-h-[52vh] w-full object-cover object-top" />
            </button>
          ) : <div className="grid h-48 place-items-center rounded-xl border border-dashed border-line text-faint">No screenshot</div>}
          <p className="mt-3 text-[12.5px] text-faint">The form is also open in the JobForge Chrome window if you want to check it there.</p>
        </div>
        <div className="min-w-0">
          <p className="mb-3 text-[13.5px] text-dim" data-selectable>{review.summary}</p>
          {inferred.length > 0 && (
            <div className="mb-3 rounded-lg border border-warn/30 bg-tint-yellow px-3 py-2 text-[12.5px] text-warn">
              {inferred.length} answer{inferred.length > 1 ? "s were" : " was"} worked out by the AI: check {inferred.length > 1 ? "them" : "it"}.
            </div>
          )}
          <div className="max-h-[46vh] space-y-1 overflow-auto pr-1">
            {review.answers.map((a, i) => (
              <div key={i} className="rounded-lg bg-well px-3 py-2">
                <div className="flex items-center gap-2 text-[12px] text-faint">
                  <span className="truncate">{a.question}</span>
                  {(a.inferred || a.source === "ai") && <Badge tone="warn">AI</Badge>}
                </div>
                <div className="mt-0.5 break-words text-[13px]" data-selectable>{a.answer || <span className="text-faint">(empty)</span>}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
      {zoom && shot && (
        <div className="fixed inset-0 z-[70] cursor-zoom-out overflow-auto bg-[#13161d]/85 p-6" onClick={() => setZoom(false)}>
          <img src={shot} alt="The filled form, full size" className="mx-auto max-w-full rounded-lg" />
        </div>
      )}
    </Modal>
  );
}
