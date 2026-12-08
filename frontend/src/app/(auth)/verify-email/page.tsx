import type { Metadata } from "next";
import { Suspense } from "react";
import { VerifyEmail } from "@/components/email-pages";

export const metadata: Metadata = { title: "Confirm your e-mail", robots: { index: false } };

// The page reads the link's token from the URL in the browser.
export default function Page() {
  return (
    <Suspense>
      <VerifyEmail />
    </Suspense>
  );
}
