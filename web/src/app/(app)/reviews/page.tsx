import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/common/states";
import { ReviewsView } from "@/features/reviews/reviews-view";

export const metadata: Metadata = { title: "Review centre" };

export default function Page() {
  return (
    <Suspense fallback={<LoadingBlock rows={8} />}>
      <ReviewsView />
    </Suspense>
  );
}
