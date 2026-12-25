"use client";

import { useMe } from "@/components/auth-gate";
import { ChatConnect } from "@/components/chat-connect";

export default function ChatPage() {
  return <ChatConnect memberships={useMe().memberships} />;
}
