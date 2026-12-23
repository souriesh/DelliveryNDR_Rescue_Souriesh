import type { Metadata } from "next";
import { CaseTable } from "@/app/(console)/cases/case-table";
import { Page } from "@/components/ui";

export const metadata: Metadata = { title: "Cases" };

export default function CasesPage() {
  return (
    <Page
      title="Rescue cases"
      lead="NDRs where a customer's choice was recorded, latest change first. To start one, open an NDR by its ID."
    >
      <CaseTable />
    </Page>
  );
}
