import type { Metadata } from "next";
import { Suspense } from "react";
import { NdrTable } from "@/app/(console)/ndrs/ndr-table";
import { Empty, Page } from "@/components/ui";

export const metadata: Metadata = { title: "Failed deliveries" };

export default function NdrsPage() {
  return (
    <Page
      title="Failed deliveries"
      lead="Every NDR stored from the TMS, latest delivery attempt first. Open one to record a choice or start its chat."
    >
      <Suspense fallback={<Empty title="Loading NDRs…" />}>
        <NdrTable />
      </Suspense>
    </Page>
  );
}
