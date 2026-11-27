import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { ProductDetailView } from "@/features/product/product-detail-view";

type Props = { params: Promise<{ productKey: string }>; searchParams: Promise<{ edition?: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `Product ${(await params).productKey}` };
}

export default async function Page({ params, searchParams }: Props) {
  const { productKey } = await params;
  const { edition } = await searchParams;
  const key = Number(productKey);
  if (!Number.isInteger(key) || key <= 0) notFound();
  const ed = edition && /^\d+$/.test(edition) ? Number(edition) : undefined;
  return <ProductDetailView productKey={key} edition={ed} />;
}
