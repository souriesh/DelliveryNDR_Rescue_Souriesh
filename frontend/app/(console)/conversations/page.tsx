import type { Metadata } from "next";
import { Suspense } from "react";
import { ConversationTable } from "@/app/(console)/conversations/conversation-table";
import { Empty, Page } from "@/components/ui";

export const metadata: Metadata = { title: "Conversations" };

export default function ConversationsPage() {
  return (
    <Page title="Conversations" lead="Every customer chat, latest message first. Open one to read it or take it over.">
      <Suspense fallback={<Empty title="Loading conversations…" />}>
        <ConversationTable />
      </Suspense>
    </Page>
  );
}
