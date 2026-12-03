"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { useUser } from "@/components/shell";
import { Button, Card, ErrorNote, PageHeader } from "@/components/ui";

export default function SettingsPage() {
  const user = useUser();
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);

  async function exportData() {
    const data = await api<unknown>("/account/export");
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "internship-hunter-export.json";
    a.click();
    URL.revokeObjectURL(url);
  }

  async function deleteAccount() {
    const typed = prompt("This permanently deletes your account, profile, resumes, feedback and applications. Type DELETE to confirm.");
    if (typed !== "DELETE") return;
    try {
      await api("/account", { method: "DELETE" });
      router.replace("/");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not delete the account");
    }
  }

  return (
    <>
      <PageHeader title="Settings" description={user ? `Signed in as ${user.email}` : undefined} />
      <div className="space-y-4">
        <Card className="flex flex-wrap items-center justify-between gap-4 p-5">
          <div>
            <h2 className="font-medium">Export your data</h2>
            <p className="text-sm text-muted">Profile, resume texts, feedback and applications, as JSON.</p>
          </div>
          <Button onClick={() => void exportData()}>Download</Button>
        </Card>
        <Card className="flex flex-wrap items-center justify-between gap-4 border-bad/30 p-5">
          <div>
            <h2 className="font-medium">Delete your account</h2>
            <p className="text-sm text-muted">Everything linked to your account is deleted. This cannot be undone.</p>
          </div>
          <Button variant="danger" onClick={() => void deleteAccount()}>Delete account</Button>
        </Card>
        <ErrorNote message={error} />
      </div>
    </>
  );
}
