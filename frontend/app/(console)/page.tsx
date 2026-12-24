import type { Metadata } from "next";
import { Overview } from "@/app/(console)/overview";
import { Page } from "@/components/ui";

export const metadata: Metadata = { title: "Overview" };

export default function OverviewPage() {
  return (
    <Page
      title="Overview"
      lead="Counted from stored data and TMS confirmations, since the pilot started. A booked delivery is not a rescue until the TMS reports it delivered."
    >
      <Overview />
    </Page>
  );
}
