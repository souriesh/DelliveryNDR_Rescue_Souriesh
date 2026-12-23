import type { Metadata } from "next";
import { Suspense } from "react";
import { CaseView } from "@/app/(console)/cases/[ndrId]/case-view";
import { Empty, Page } from "@/components/ui";

export const metadata: Metadata = { title: "Case" };

export default function CasePage() {
  return (
    <Page
      title="Rescue case"
      lead="Record what the customer wants. It is written to the TMS, so the courier acts on it."
    >
      <Suspense fallback={<Empty title="Loading case…" />}>
        <CaseView />
      </Suspense>
    </Page>
  );
}
