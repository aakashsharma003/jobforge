import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Loader2, TriangleAlert } from "lucide-react";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { Button, ToastProvider } from "./components/ui";
import { connect } from "./lib/api";
import { LiveProvider } from "./lib/live";
import "./index.css";

const qc = new QueryClient({
  defaultOptions: { queries: { staleTime: 5000, retry: 1, refetchOnWindowFocus: true } },
});

function Boot() {
  const [state, setState] = useState<"wait" | "ok" | string>("wait");
  const start = () => {
    setState("wait");
    connect().then(() => setState("ok"), (e: Error) => setState(e.message));
  };
  useEffect(start, []);

  if (state === "wait")
    return (
      <div className="grid h-full place-items-center">
        <div className="flex flex-col items-center gap-3 text-dim">
          <Loader2 className="size-6 animate-spin text-brand" />
          Starting JobForge…
        </div>
      </div>
    );
  if (state !== "ok")
    return (
      <div className="grid h-full place-items-center p-8">
        <div className="max-w-md text-center">
          <TriangleAlert className="mx-auto mb-3 size-8 text-warn" />
          <div className="text-[16px] font-semibold">Couldn't start the JobForge backend</div>
          <p className="mt-2 text-[13px] text-dim">{state}</p>
          <Button className="mt-5" variant="primary" onClick={start}>Try again</Button>
        </div>
      </div>
    );
  return (
    <ToastProvider>
      {(push) => (
        <LiveProvider onToast={push}>
          <App />
        </LiveProvider>
      )}
    </ToastProvider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <Boot />
    </QueryClientProvider>
  </StrictMode>,
);
