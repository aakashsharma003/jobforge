import { Ban, ExternalLink, Plus, Rocket, Search, Sparkles, Undo2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { Go } from "../App";
import {
  Badge, Button, Card, Drawer, Empty, Input, Labeled, Modal, PageHeader, Score, Segmented, Select, Spinner, cx,
} from "../components/ui";
import { fileUrl, openExternal, patch, post } from "../lib/api";
import { ago, label, statusTone, when } from "../lib/format";
import { useAction, useJob, useJobs, useOverview, useSettings } from "../lib/hooks";
import { useLive } from "../lib/live";
import type { Job } from "../lib/types";

const VIEWS = {
  todo: { label: "To apply", status: "ranked,ready" },
  waiting: { label: "Waiting on you", status: "needs_input" },
  new: { label: "Not ranked", status: "new" },
  done: { label: "Applied", status: "submitted,unconfirmed" },
  stuck: { label: "Blocked", status: "blocked,failed" },
  all: { label: "All", status: "" },
} as const;
type View = keyof typeof VIEWS;
const PAGE = 50;

export function JobsPage({ go }: { go: Go }) {
  const [view, setView] = useState<View>("todo");
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [source, setSource] = useState("");
  const [sort, setSort] = useState("score");
  const [offset, setOffset] = useState(0);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [searching, setSearching] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 250);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => setOffset(0), [view, debounced, source, sort]);

  const { data, isFetching } = useJobs({ status: VIEWS[view].status, q: debounced, source, sort, limit: PAGE, offset });
  const { data: ov } = useOverview();
  const live = useLive();
  const tasks = { ...ov?.tasks, ...live.tasks };
  const rank = useAction(() => post("/api/tasks/rank", { limit: 200 }), "Ranking started");
  const setStatus = useAction(({ ids, status }: { ids: string[]; status: string }) =>
    Promise.all(ids.map((id) => patch(`/api/jobs/${id}`, { status }))), (r) => `${r.length} job${r.length > 1 ? "s" : ""} updated`);

  const items = data?.items ?? [];
  const allPicked = items.length > 0 && items.every((j) => picked.has(j.id));
  const toggle = (id: string) => setPicked((s) => {
    const n = new Set(s);
    if (n.has(id)) n.delete(id); else n.add(id);
    return n;
  });

  return (
    <>
      <PageHeader eyebrow="Pipeline" title="Your jobs, *ranked by fit.*" subtitle={`${data?.total ?? "…"} in this view · scored against your resume · pick any to apply.`}
        actions={<>
          <Button icon={<Plus className="size-4" />} onClick={() => setAdding(true)}>Add a link</Button>
          <Button icon={<Search className="size-4" />} loading={tasks.search?.running} onClick={() => setSearching(true)}>Find jobs</Button>
          <Button icon={<Sparkles className="size-4" />} loading={tasks.rank?.running} disabled={!ov?.ai.ok}
            onClick={() => rank.mutate(undefined)}>Rank new</Button>
        </>} />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented value={view} onChange={setView}
          options={(Object.keys(VIEWS) as View[]).map((v) => ({ value: v, label: VIEWS[v].label }))} />
        <div className="relative min-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-faint" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search title, company, city" className="pl-9" />
        </div>
        <Select value={source} onChange={(e) => setSource(e.target.value)} className="w-36">
          <option value="">All sources</option>
          {data?.sources.map((s) => <option key={s} value={s}>{s}</option>)}
        </Select>
        <Select value={sort} onChange={(e) => setSort(e.target.value)} className="w-36">
          <option value="score">Best fit</option>
          <option value="new">Newest</option>
          <option value="company">Company</option>
        </Select>
      </div>

      {picked.size > 0 && (
        <div className="anim-rise sticky top-0 z-10 mb-3 flex items-center gap-3 rounded-xl border border-brand/25 bg-tint-violet px-4 py-2.5">
          <span className="text-[13px] font-medium">{picked.size} picked</span>
          <div className="flex-1" />
          <Button size="sm" variant="ghost" onClick={() => setPicked(new Set())}>Clear</Button>
          <Button size="sm" icon={<Ban className="size-3.5" />}
            onClick={() => { setStatus.mutate({ ids: [...picked], status: "skipped" }); setPicked(new Set()); }}>Skip</Button>
          <Button size="sm" variant="primary" icon={<Rocket className="size-3.5" />}
            onClick={() => go("apply", { jobIds: [...picked] })}>Apply to {picked.size}</Button>
        </div>
      )}

      <Card pad={false} className="overflow-hidden">
        {items.length === 0 ? (
          isFetching ? <div className="grid h-48 place-items-center"><Spinner /></div> :
            <Empty icon={<Search className="size-5" />} title="Nothing here">
              {view === "todo" ? "Find jobs and rank them, or add a job link you found yourself." : "Try another view or search."}
            </Empty>
        ) : (
          <table className="w-full table-fixed text-[13.5px]">
            <thead>
              <tr className="border-b border-line text-left text-[12px] text-faint">
                <th className="w-10 py-2.5 pl-4">
                  <input type="checkbox" aria-label="Pick all" checked={allPicked} className="accent-[#13161d]"
                    onChange={() => setPicked(allPicked ? new Set() : new Set(items.map((j) => j.id)))} />
                </th>
                <th className="w-14 py-2.5 font-medium">Fit</th>
                <th className="py-2.5 font-medium">Role</th>
                <th className="hidden w-[200px] py-2.5 font-medium xl:table-cell">Where</th>
                <th className="w-[150px] py-2.5 font-medium">Applies on</th>
                <th className="w-[120px] py-2.5 font-medium">Status</th>
                <th className="w-[90px] py-2.5 pr-4 text-right font-medium">Found</th>
              </tr>
            </thead>
            <tbody className={cx(isFetching && "opacity-70")}>
              {items.map((j) => (
                <tr key={j.id} onClick={() => setOpen(j.id)}
                  className={cx("cursor-pointer border-b border-line/60 transition last:border-0 hover:bg-panel-2",
                    picked.has(j.id) && "bg-tint-violet/50")}>
                  <td className="py-2.5 pl-4" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" aria-label={`Pick ${j.title}`} checked={picked.has(j.id)} onChange={() => toggle(j.id)}
                      className="accent-[#13161d]" />
                  </td>
                  <td className="py-2"><Score value={j.score} /></td>
                  <td className="py-2.5 pr-4">
                    <div className="truncate font-medium">{j.title}</div>
                    <div className="truncate text-[12.5px] text-dim">{j.company}</div>
                  </td>
                  <td className="hidden truncate py-2.5 pr-4 text-dim xl:table-cell">{j.location || "–"}</td>
                  <td className="py-2.5 pr-4"><PlatformTag job={j} /></td>
                  <td className="py-2.5 pr-4"><Badge tone={statusTone(j.status)}>{label(j.status)}</Badge></td>
                  <td className="whitespace-nowrap py-2.5 pr-4 text-right text-[12.5px] text-faint">{ago(j.found_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {data && data.total > PAGE && (
        <div className="mt-3 flex items-center justify-end gap-3 text-[13px] text-dim">
          {offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}
          <Button size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
          <Button size="sm" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</Button>
        </div>
      )}

      <JobDrawer id={open} onClose={() => setOpen(null)} go={go} />
      <AddJob open={adding} onClose={() => setAdding(false)} />
      <SearchJobs open={searching} onClose={() => setSearching(false)} targets={ov?.profile?.targets ?? []} />
    </>
  );
}

function PlatformTag({ job }: { job: Pick<Job, "platform" | "found_on" | "off"> }) {
  const via = job.found_on && job.found_on !== job.platform ? job.found_on : null;
  if (job.off)
    return <span className="inline-flex min-w-0 max-w-full items-center gap-1.5 text-[12.5px] text-faint"
      title={`${job.platform}${via ? `, found on ${via}` : ""}. You switched ${job.off} off: JobForge won't apply to it.`}>
      <span className="truncate line-through">{job.platform}</span>
      <Badge className="shrink-0 whitespace-nowrap">{job.off} off</Badge></span>;
  const parked = job.platform === "LinkedIn" || job.platform === "Indeed";
  return (
    <span className="inline-flex items-center gap-1.5 text-[12.5px] text-dim" title={parked ? "Easy Apply is parked: JobForge follows the link to the company's site" : ""}>
      {job.platform}
      {parked && <span className="text-faint">→ site</span>}
      {via && <span className="text-faint">via {via}</span>}
    </span>
  );
}

function JobDrawer({ id, onClose, go }: { id: string | null; onClose: () => void; go: Go }) {
  const { data: job, isLoading } = useJob(id);
  const setStatus = useAction((status: string) => patch(`/api/jobs/${id}`, { status }), "Updated");
  const done = job && ["submitted", "unconfirmed"].includes(job.status);
  const offPlatform = !!job?.off;

  return (
    <Drawer open={!!id} onClose={onClose}
      title={job ? (
        <div>
          <div className="flex items-center gap-2"><Badge tone={statusTone(job.status)}>{label(job.status)}</Badge>
            <span className="text-[12px] text-faint">{job.platform} · from {job.source}</span></div>
          <div className="mt-1.5 text-[17px] font-semibold leading-snug">{job.title}</div>
          <div className="text-dim">{job.company}{job.location ? ` · ${job.location}` : ""}</div>
        </div>
      ) : "Job"}
      footer={job && <>
        <Button variant="ghost" icon={<ExternalLink className="size-4" />} onClick={() => openExternal(job.url)}>Open job page</Button>
        <div className="flex-1" />
        {job.status === "skipped" ? (
          <Button icon={<Undo2 className="size-4" />} onClick={() => setStatus.mutate("ranked")}>Put back</Button>
        ) : !done && <Button icon={<Ban className="size-4" />} onClick={() => setStatus.mutate("skipped")}>Skip</Button>}
        {!done && (offPlatform
          ? <Button disabled title={`${job.off} is switched off in Settings`}>{job.off} is off</Button>
          : <Button variant="primary" icon={<Rocket className="size-4" />} onClick={() => go("apply", { jobIds: [job.id] })}>Apply</Button>)}
      </>}>
      {isLoading || !job ? <div className="grid h-40 place-items-center"><Spinner /></div> : (
        <div className="space-y-6">
          <div className="flex items-center gap-4 rounded-xl bg-well p-4">
            <Score value={job.score} />
            <p className="flex-1 text-[13px] text-dim" data-selectable>{job.score_reason || "Not ranked yet."}</p>
          </div>
          {job.applications.length > 0 && (
            <div>
              <h3 className="mb-2 text-[12px] font-semibold uppercase tracking-wider text-faint">Tries</h3>
              <div className="space-y-2">
                {job.applications.map((a) => (
                  <div key={a.id} className="rounded-xl border border-line p-3">
                    <div className="flex items-center gap-2 text-[12.5px]">
                      <Badge tone={statusTone(a.outcome)}>{label(a.outcome)}</Badge>
                      <span className="text-faint">{label(a.mode)} · {when(a.at)}</span>
                    </div>
                    {(a.reason || a.summary) && <p className="mt-2 text-[13px] text-dim" data-selectable>{a.summary || a.reason}</p>}
                    {a.screenshot && (
                      <img src={fileUrl(a.screenshot)} alt="Form at the end of this try" loading="lazy"
                        className="mt-2 max-h-64 w-full rounded-lg border border-line object-cover object-top" />
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
          {job.description && (
            <div>
              <h3 className="mb-2 text-[12px] font-semibold uppercase tracking-wider text-faint">Description</h3>
              <div className="whitespace-pre-wrap text-[13px] leading-relaxed text-dim" data-selectable>
                {job.description.slice(0, 8000).replace(/\*\*/g, "").replace(/^\* /gm, "• ")}
              </div>
            </div>
          )}
        </div>
      )}
    </Drawer>
  );
}

function AddJob({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const add = useAction(() => post("/api/jobs", { url, title, company }), "Job added: it's at the top of To apply");
  const submit = () => add.mutate(undefined, { onSuccess: () => { setUrl(""); setTitle(""); setCompany(""); onClose(); } });
  return (
    <Modal open={open} onClose={onClose} title="Add a job link"
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={add.isPending} disabled={!/^https?:\/\//.test(url.trim())} onClick={submit}>Add</Button></>}>
      <div className="space-y-4">
        <Labeled label="Job link" hint="The page with the Apply button: Workday, Greenhouse, Lever, Naukri, a company site…">
          <Input autoFocus value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" />
        </Labeled>
        <div className="grid grid-cols-2 gap-3">
          <Labeled label="Title (optional)"><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Labeled>
          <Labeled label="Company (optional)"><Input value={company} onChange={(e) => setCompany(e.target.value)} /></Labeled>
        </div>
      </div>
    </Modal>
  );
}

function SearchJobs({ open, onClose, targets }: { open: boolean; onClose: () => void; targets: string[] }) {
  const [titles, setTitles] = useState("");
  const [location, setLocation] = useState("");
  const { data: st } = useSettings();
  const [hours, setHours] = useState("72");
  const [sites, setSites] = useState<string[]>(["naukri", "linkedin", "indeed"]);
  const initial = useMemo(() => (st?.settings.search_titles.length ? st.settings.search_titles : targets.slice(0, 4)).join(", "),
    [targets, st]);
  useEffect(() => { if (open && !titles) setTitles(initial); }, [open, initial, titles]);
  useEffect(() => { if (open && !location) setLocation(st?.settings.search_location || "India"); }, [open, location, st]);
  const run = useAction(() => post("/api/tasks/search", {
    titles: titles.split(",").map((t) => t.trim()).filter(Boolean), location, sites, hours_old: Number(hours) || 72,
  }), "Searching: new jobs appear under Not ranked");

  return (
    <Modal open={open} onClose={onClose} title="Find jobs"
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={run.isPending} disabled={!sites.length}
          onClick={() => run.mutate(undefined, { onSuccess: onClose })}>Search</Button></>}>
      <div className="space-y-4">
        <Labeled label="Job titles" hint="Comma separated. Starts from the titles your resume points to.">
          <Input value={titles} onChange={(e) => setTitles(e.target.value)} />
        </Labeled>
        <div className="grid grid-cols-2 gap-3">
          <Labeled label="Location"><Input value={location} onChange={(e) => setLocation(e.target.value)} /></Labeled>
          <Labeled label="Posted within">
            <Select value={hours} onChange={(e) => setHours(e.target.value)}>
              <option value="24">1 day</option><option value="72">3 days</option><option value="168">1 week</option>
              <option value="336">2 weeks</option>
            </Select>
          </Labeled>
        </div>
        <div>
          <span className="mb-1.5 block text-[13px] font-medium">Sites</span>
          <div className="flex gap-2">
            {["naukri", "linkedin", "indeed"].map((s) => (
              <button key={s} onClick={() => setSites((all) => all.includes(s) ? all.filter((x) => x !== s) : [...all, s])}
                aria-pressed={sites.includes(s)}
                className={cx("h-8 cursor-pointer rounded-lg border px-3 text-[13px] capitalize transition",
                  sites.includes(s) ? "border-ink/40 bg-tint-violet text-ink" : "border-line text-dim hover:text-ink")}>{s}</button>
            ))}
          </div>
        </div>
      </div>
    </Modal>
  );
}
