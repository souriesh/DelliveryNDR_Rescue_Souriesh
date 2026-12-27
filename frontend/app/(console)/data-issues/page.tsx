import type { Metadata } from "next";
import { IssueTable } from "@/app/(console)/data-issues/issue-table";
import { Page } from "@/components/ui";

export const metadata: Metadata = { title: "Data issues" };

export default function DataIssuesPage() {
  return (
    <Page
      title="Data issues"
      lead="Records the TMS sent that could not be used, and why. When a record is corrected in the TMS, the next scan stores it and marks it resolved here."
    >
      <IssueTable />
    </Page>
  );
}
