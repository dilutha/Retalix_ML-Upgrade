import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock, PageHeader } from "@/components/common/states";
import { ProductTable } from "@/features/catalogue/product-table";

export const metadata: Metadata = { title: "Catalogue explorer" };

export default function Page() {
  return (
    <>
      <PageHeader title="Catalogue explorer"
        description="Every product listed in catalogue editions 88–94 with its outcome, sales and, where scored, its current risk estimate." />
      <Suspense fallback={<LoadingBlock rows={8} />}>
        <ProductTable mode="catalogue" />
      </Suspense>
    </>
  );
}
