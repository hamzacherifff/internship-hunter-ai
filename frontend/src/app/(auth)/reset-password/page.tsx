import type { Metadata } from "next";
import { Suspense } from "react";
import { ResetPassword } from "@/components/email-pages";

export const metadata: Metadata = { title: "Choose a new password", robots: { index: false } };

// The page reads the link's token from the URL in the browser.
export default function Page() {
  return (
    <Suspense>
      <ResetPassword />
    </Suspense>
  );
}
