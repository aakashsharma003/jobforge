import { History as HistoryIcon, ImageOff } from "lucide-react";
import { useMemo, useState } from "react";
import { Badge, Card, Empty, PageHeader, Segmented, Spinner, cx } from "../components/ui";
import { fileUrl } from "../lib/api";
import { MODE_LABEL, label, statusTone, when } from "../lib/format";
import { useHistory } from "../lib/hooks";
import type { Application } from "../lib/types";

export function HistoryPage() {
  const { data, isLoading } = useHistory();
  const [mode, setMode] = useState("real");
  const [open, setOpen] = useState<Application | null>(null);
  const list = useMemo(() => (data ?? []).filter((a) => mode === "all" || (mode === "real" ? a.mode !== "dry_run" : a.mode === "dry_run")), [data, mode]);

  return (
    <>
      <PageHeader eyebrow="History" title="Every try, *on record.*" subtitle="Every try, with what JobForge saw at the end." actions={
        <Segmented value={mode} onChange={setMode} options={[{ value: "real", label: "Real" }, { value: "dry", label: "Dry runs" }, { value: "all", label: "All" }]} />} />
      <div className="grid gap-5 lg:grid-cols-[1fr_1.1fr]">
        <Card pad={false}>
          {isLoading ? <div className="grid h-40 place-items-center"><Spinner /></div> : list.length === 0 ? (
            <Empty icon={<HistoryIcon className="size-5" />} title="Nothing yet" />
          ) : (
            <div className="max-h-[calc(100vh-190px)] divide-y divide-line/60 overflow-auto">
              {list.map((a) => (
                <button key={a.id} onClick={() => setOpen(a)}
                  className={cx("flex w-full cursor-pointer items-start gap-3 px-5 py-3 text-left transition hover:bg-panel-2",
                    open?.id === a.id && "bg-tint-violet")}>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[13.5px] font-medium">{a.title ?? a.job_id}</div>
                    <div className="truncate text-[12.5px] text-dim">{a.company} · {when(a.at)}</div>
                  </div>
                  <div className="flex flex-col items-end gap-1">
                    <Badge tone={statusTone(a.outcome)}>{label(a.outcome)}</Badge>
                    <span className="text-[11px] text-faint">{MODE_LABEL[a.mode] ?? a.mode}</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </Card>
        <Card title={open ? `${open.title ?? ""}` : "Details"}>
          {!open ? <Empty title="Pick a try on the left" /> : (
            <div className="space-y-3 text-[13px]" data-selectable>
              <div className="flex flex-wrap gap-2">
                <Badge tone={statusTone(open.outcome)}>{label(open.outcome)}</Badge>
                <Badge>{MODE_LABEL[open.mode] ?? open.mode}</Badge>
                {open.steps ? <Badge>{open.steps} steps</Badge> : null}
                {open.model && <Badge>{open.model}</Badge>}
              </div>
              {open.reason && <p className="text-dim"><span className="text-faint">Why: </span>{open.reason}</p>}
              {open.summary && <p className="text-dim">{open.summary}</p>}
              {open.screenshot ? <img src={fileUrl(open.screenshot)} alt="The form at the end of this try" className="rounded-lg border border-line" />
                : <div className="flex items-center gap-2 text-faint"><ImageOff className="size-4" /> No screenshot</div>}
            </div>
          )}
        </Card>
      </div>
    </>
  );
}
