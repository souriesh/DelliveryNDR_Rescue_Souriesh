import { Suspense } from "react";
import { NdrTable } from "@/app/(console)/ndr-table";
import { Empty, Page } from "@/components/ui";

export default function NdrsPage() {
  return (
    <Page
      title="Failed deliveries"
      lead="Every NDR stored from the TMS, latest delivery attempt first. Customer names, phone numbers and addresses stay hidden until this console has a login."
    >
      <Suspense fallback={<Empty title="Loading NDRs…" />}>
        <NdrTable />
      </Suspense>
    </Page>
  );
}
