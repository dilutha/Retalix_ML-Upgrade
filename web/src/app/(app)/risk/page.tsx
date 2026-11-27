import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock, PageHeader } from "@/components/common/states";
import { ProductTable } from "@/features/catalogue/product-table";

export const metadata: Metadata = { title: "Product risk" };

export default function Page() {
  return (
    <>
      <PageHeader title="Product risk explorer"
        description="Calibrated discontinuation probabilities from the production model, highest risk first. Edition 93 is a back-test with known outcomes; edition 94 is the live catalogue." />
      <Suspense fallback={<LoadingBlock rows={8} />}>
        <ProductTable mode="risk" />
      </Suspense>
    </>
  );
}
