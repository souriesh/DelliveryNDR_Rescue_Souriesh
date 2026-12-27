import type { Metadata } from "next";
import { Runs } from "@/app/(console)/ingestion/runs";
import { TestDelivery } from "@/app/(console)/ingestion/test-delivery";
import { Page } from "@/components/ui";

export const metadata: Metadata = { title: "Ingestion" };

export default function IngestionPage() {
  return (
    <Page
      title="Ingestion"
      lead="How NDRs reach this system. A full scan runs every 5 minutes, and a quick check of the newest pages every minute in between."
    >
      <Runs />
      <TestDelivery />
    </Page>
  );
}
