import type { Metadata } from "next";
import { QuarantineTable } from "@/app/(console)/quarantine/quarantine-table";
import { Page } from "@/components/ui";

export const metadata: Metadata = { title: "Quarantine" };

export default function QuarantinePage() {
  return (
    <Page
      title="Quarantine"
      lead="Records the TMS sent that could not be used, and why. When a record is corrected in the TMS, the next scan stores it and marks it resolved here."
    >
      <QuarantineTable />
    </Page>
  );
}
