import type { Metadata } from "next";
import { BrandList } from "@/app/(console)/brands/brand-list";
import { Page } from "@/components/ui";

export const metadata: Metadata = { title: "Brand settings" };

export default function BrandsPage() {
  return (
    <Page
      title="Brand settings"
      lead="How the assistant talks to the customers of each brand, and what it may offer them. A change counts from the next message on. STOP and asking for a person always work."
    >
      <BrandList />
    </Page>
  );
}
