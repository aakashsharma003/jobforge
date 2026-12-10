import { Copy, Eye, EyeOff, KeyRound } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, Empty, PageHeader, Spinner, useToast } from "../components/ui";
import { post } from "../lib/api";
import { ago } from "../lib/format";
import { useAccounts } from "../lib/hooks";

export function AccountsPage() {
  const { data, isLoading } = useAccounts();
  const toast = useToast();
  const [password, setPassword] = useState<string | null>(null);

  const reveal = async () => {
    if (password) return setPassword(null);
    try {
      setPassword((await post<{ password: string }>("/api/accounts/password")).password);
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  return (
    <>
      <PageHeader eyebrow="Accounts" title="Your job-site *accounts.*" subtitle="Job-site accounts JobForge made or signed in to for you. Only with your OK, never in a dry run." />
      <Card className="mb-5" title="Your JobForge password">
        <div className="flex flex-wrap items-center gap-3">
          <code className="min-w-[220px] flex-1 rounded-lg bg-well px-3 py-2 font-mono text-[13px]" data-selectable>
            {password ?? "••••••••••••••••"}
          </code>
          <Button icon={password ? <EyeOff className="size-4" /> : <Eye className="size-4" />} onClick={reveal}>{password ? "Hide" : "Show"}</Button>
          {password && <Button icon={<Copy className="size-4" />} onClick={() => navigator.clipboard.writeText(password).then(() => toast("Copied"))}>Copy</Button>}
        </div>
        <p className="mt-3 text-[12.5px] text-faint">One strong password for every site account, kept encrypted on this computer. Use it if you sign in to one of these sites yourself.</p>
      </Card>
      <Card pad={false}>
        {isLoading ? <div className="grid h-32 place-items-center"><Spinner /></div> : !data?.length ? (
          <Empty icon={<KeyRound className="size-5" />} title="No accounts yet">
            When a site like Workday needs an account and you allowed it, it shows up here.</Empty>
        ) : (
          <table className="w-full text-[13.5px]">
            <thead><tr className="border-b border-line text-left text-[12px] text-faint">
              <th className="py-2.5 pl-5 font-medium">Site</th><th className="py-2.5 font-medium">Email</th>
              <th className="py-2.5 font-medium">State</th><th className="py-2.5 pr-5 text-right font-medium">Updated</th></tr></thead>
            <tbody>
              {data.map((a) => (
                <tr key={a.host} className="border-b border-line/60 last:border-0">
                  <td className="py-3 pl-5 font-medium" data-selectable>{a.host}</td>
                  <td className="py-3 text-dim" data-selectable>{a.email}</td>
                  <td className="py-3"><Badge tone={a.status === "verified" ? "ok" : a.status === "failed" ? "bad" : "brand"}>{a.status}</Badge></td>
                  <td className="py-3 pr-5 text-right text-faint">{ago(a.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  );
}
