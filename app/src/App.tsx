import {
  Briefcase, CircleHelp, History, KeyRound, ScrollText, LayoutDashboard, Plug, Rocket, Settings as SettingsIcon, UserRound,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { AgentBar } from "./components/Activity";
import { Reminder } from "./components/Reminder";
import { ReviewDialog } from "./components/ReviewDialog";
import { cx } from "./components/ui";
import { useOnboarding, useOverview } from "./lib/hooks";
import { useLive } from "./lib/live";
import { AccountsPage } from "./pages/Accounts";
import { ConnectionsPage } from "./pages/Connections";
import { Onboarding } from "./pages/Onboarding";
import { ApplyPage } from "./pages/Apply";
import { DashboardPage } from "./pages/Dashboard";
import { FailuresPage } from "./pages/Failures";
import { HistoryPage } from "./pages/History";
import { JobsPage } from "./pages/Jobs";
import { ProfilePage } from "./pages/Profile";
import { QuestionsPage } from "./pages/Questions";
import { SettingsPage } from "./pages/Settings";

export type Page = "dashboard" | "jobs" | "apply" | "questions" | "profile" | "connections" | "accounts" | "history"
  | "failures" | "settings";
export type Go = (p: Page, opts?: { jobIds?: string[] }) => void;

const NAV: { id: Page; label: string; icon: ReactNode; group?: string }[] = [
  { id: "dashboard", label: "Dashboard", icon: <LayoutDashboard className="size-[18px]" /> },
  { id: "jobs", label: "Jobs", icon: <Briefcase className="size-[18px]" /> },
  { id: "apply", label: "Apply", icon: <Rocket className="size-[18px]" /> },
  { id: "questions", label: "Questions", icon: <CircleHelp className="size-[18px]" /> },
  { id: "profile", label: "Profile & answers", icon: <UserRound className="size-[18px]" />, group: "You" },
  { id: "connections", label: "Connections", icon: <Plug className="size-[18px]" /> },
  { id: "accounts", label: "Accounts", icon: <KeyRound className="size-[18px]" /> },
  { id: "history", label: "History", icon: <History className="size-[18px]" /> },
  { id: "failures", label: "Failure log", icon: <ScrollText className="size-[18px]" /> },
  { id: "settings", label: "Settings", icon: <SettingsIcon className="size-[18px]" /> },
];

export default function App() {
  const [page, setPage] = useState<Page>("dashboard");
  const [preselect, setPreselect] = useState<string[]>([]);
  const live = useLive();
  const { data: ov } = useOverview();
  const onboarding = useOnboarding();
  const run = live.run ?? ov?.run;

  const go: Go = (p, opts) => {
    if (opts?.jobIds) setPreselect(opts.jobIds);
    setPage(p);
  };

  // Keyboard: Ctrl/Cmd + 1..8 moves between screens.
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      const n = Number(e.key);
      if (n >= 1 && n <= NAV.length) {
        e.preventDefault();
        setPage(NAV[n - 1].id);
      }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  const badge = (id: Page): ReactNode => {
    if (id === "questions" && ov?.pending_questions)
      return <span className="num rounded-md bg-accent px-1.5 text-[11px] font-semibold text-white">{ov.pending_questions}</span>;
    if (id === "apply" && (live.review || ov?.review))
      return <span className="rounded-md bg-ok px-1.5 font-mono text-[10px] font-semibold uppercase text-white">review</span>;
    if (id === "failures")
      return <span className="rounded-md border border-line px-1.5 font-mono text-[9.5px] font-semibold uppercase tracking-wider text-faint">beta</span>;
    if (id === "apply" && run?.running)
      return <span className="pulse-dot size-2 rounded-full bg-brand text-brand" />;
    return null;
  };

  if (onboarding.data && !onboarding.data.done)
    return <Onboarding onDone={() => {
      sessionStorage.setItem("jobforge.reminded", "1"); // just went through setup: no reminder on top of it
      onboarding.refetch();
      setPage("dashboard");
    }} />;

  return (
    <div className="flex h-full">
      <aside className="flex w-[236px] shrink-0 flex-col border-r border-line bg-side">
        <div className="flex items-center gap-2.5 px-5 pb-6 pt-6">
          <div className="serif grid size-9 place-items-center rounded-[10px] bg-ink text-[19px] font-semibold italic text-bg shadow-[0_8px_18px_-10px_rgba(19,22,29,.8)]">
            J
          </div>
          <div>
            <div className="text-[15px] font-bold leading-tight tracking-tight">JobForge</div>
            <div className="font-mono text-[10px] uppercase tracking-[.14em] text-faint">auto-apply</div>
          </div>
        </div>
        <nav className="flex-1 space-y-0.5 px-3" aria-label="Screens">
          {NAV.map((n, i) => (
            <div key={n.id}>
              {n.group && <div className="eyebrow px-3 pb-2 pt-6 !text-faint">{n.group}</div>}
              <button onClick={() => setPage(n.id)} aria-current={page === n.id ? "page" : undefined} title={`Ctrl+${i + 1}`}
                className={cx("flex h-9 w-full cursor-pointer items-center gap-3 rounded-[10px] px-3 text-[13.5px] font-semibold transition",
                  page === n.id ? "bg-panel text-ink shadow-[0_1px_2px_rgba(19,22,29,.08),0_0_0_1px_#dde1e8]"
                    : "text-dim hover:bg-panel/60 hover:text-ink")}>
                <span className={page === n.id ? "text-accent" : "text-faint"}>{n.icon}</span>
                <span className="flex-1 text-left">{n.label}</span>
                {badge(n.id)}
              </button>
            </div>
          ))}
        </nav>
        <div className="border-t border-line px-5 py-3.5 text-[12px]">
          <div className="flex items-center gap-2 text-dim">
            <span className={cx("size-2 rounded-full", live.connected ? "bg-ok" : "bg-warn")} />
            <span className="font-medium">{live.connected ? "Engine connected" : "Reconnecting…"}</span>
          </div>
          {ov?.ai && (
            <div className="mt-1 truncate font-mono text-[10.5px] text-faint" title={ov.ai.error}>
              AI: {ov.ai.ok ? `${ov.ai.provider} · ${ov.ai.model}` : "not set up"}
            </div>
          )}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
      {run?.running && page !== "apply" && <AgentBar run={run} onOpen={() => setPage("apply")} />}
      <Reminder go={setPage} />
      <main className="min-w-0 flex-1 overflow-auto">
        <div key={page} className="anim-fade mx-auto max-w-[1280px] px-10 py-9">
          {page === "dashboard" && <DashboardPage go={go} />}
          {page === "jobs" && <JobsPage go={go} />}
          {page === "apply" && <ApplyPage preselect={preselect} clearPreselect={() => setPreselect([])} go={go} />}
          {page === "questions" && <QuestionsPage go={go} />}
          {page === "profile" && <ProfilePage go={go} />}
          {page === "connections" && <ConnectionsPage go={go} />}
          {page === "accounts" && <AccountsPage />}
          {page === "history" && <HistoryPage />}
          {page === "failures" && <FailuresPage go={go} />}
          {page === "settings" && <SettingsPage />}
        </div>
      </main>
      </div>
      <ReviewDialog />
    </div>
  );
}
