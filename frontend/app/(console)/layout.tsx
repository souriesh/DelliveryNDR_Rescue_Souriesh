import { Header } from "@/components/header";
import { StatusProvider } from "@/components/status";

/** The staff screens. The customer chat in app/chat has none of this. */
export default function ConsoleLayout({ children }: { children: React.ReactNode }) {
  return (
    <StatusProvider>
      <Header />
      {children}
    </StatusProvider>
  );
}
