import type { Metadata } from "next";

import { ModelsView } from "@/features/models/models-view";

export const metadata: Metadata = { title: "Model intelligence" };

export default function Page() {
  return <ModelsView />;
}
