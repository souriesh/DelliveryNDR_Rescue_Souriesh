import type { Metadata } from "next";
import { ChatFromLink } from "@/app/chat/chat-from-link";

export const metadata: Metadata = {
  title: { absolute: "Your delivery" },
  description: "Choose what happens with your delivery",
  robots: { index: false },
};

export default function ChatPage() {
  return <ChatFromLink />;
}
