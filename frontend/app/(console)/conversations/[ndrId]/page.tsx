import type { Metadata } from "next";
import { Suspense } from "react";
import { ConversationView } from "@/app/(console)/conversations/[ndrId]/conversation-view";

export const metadata: Metadata = { title: "Conversation" };

export default function ConversationPage() {
  return (
    <Suspense fallback={<p className="p-10 text-center text-muted">Loading conversation…</p>}>
      <ConversationView />
    </Suspense>
  );
}
