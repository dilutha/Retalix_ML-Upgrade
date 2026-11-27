"use client";

import { ArrowDown, ArrowUp, ArrowUpDown, Search, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { OutcomeBadge, ReviewStatusBadge, RiskBadge } from "@/components/common/badges";
import { FilterSelect } from "@/components/common/filter-select";
import { EmptyState, ErrorState, LoadingBlock, Pagination } from "@/components/common/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type ProductQuery, useLookups, usePredictions, useProducts } from "@/lib/api/hooks";
import type { ProductListItem } from "@/lib/api/types";
import { fmtInt, fmtMoney, fmtPct, seasonLabel } from "@/lib/format";
import { cn } from "@/lib/utils";

type Mode = "catalogue" | "risk";
const NUMERIC = ["edition", "product_key", "supplier", "hierarchy_level1", "hierarchy_level2", "page"] as const;

/** Filter state lives in the URL so views can be shared and survive reloads. */
export function useQueryState(defaults: ProductQuery) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const query = useMemo(() => {
    const q: ProductQuery = { ...defaults };
    params.forEach((value, key) => {
      (q as Record<string, unknown>)[key] = (NUMERIC as readonly string[]).includes(key) ? Number(value) : value;
    });
    return q;
  }, [params, defaults]);
  const update = (patch: Partial<ProductQuery>) => {
    const next = new URLSearchParams(params.toString());
    for (const [key, value] of Object.entries({ ...patch, page: patch.page ?? 1 })) {
      if (value === undefined || value === null || value === "") next.delete(key);
      else next.set(key, String(value));
    }
    if (next.get("page") === "1") next.delete("page");
    router.replace(`${pathname}${next.toString() ? `?${next}` : ""}`, { scroll: false });
  };
  return [query, update] as const;
}

function SortHeader({ label, field, query, onSort, className }: {
  label: string; field: string; query: ProductQuery; onSort: (f: string) => void; className?: string;
}) {
  const active = query.sort === field;
  const Icon = !active ? ArrowUpDown : query.order === "desc" ? ArrowDown : ArrowUp;
  return (
    <TableHead className={className} aria-sort={active ? (query.order === "desc" ? "descending" : "ascending") : "none"}>
      <button className="inline-flex items-center gap-1 hover:text-foreground" onClick={() => onSort(field)}>
        {label}
        <Icon className={cn("size-3", !active && "opacity-40")} aria-hidden />
      </button>
    </TableHead>
  );
}

export function ProductTable({ mode }: { mode: Mode }) {
  const defaults = useMemo<ProductQuery>(
    () => (mode === "risk" ? { sort: "probability", order: "desc", page_size: 25 } : { sort: "product_key", order: "asc", page_size: 25 }),
    [mode],
  );
  const [query, update] = useQueryState(defaults);
  const lookups = useLookups();
  const result = (mode === "risk" ? usePredictions : useProducts)(query);
  const [search, setSearch] = useState(query.product_key ? String(query.product_key) : "");
  useEffect(() => setSearch(query.product_key ? String(query.product_key) : ""), [query.product_key]);

  const onSort = (field: string) =>
    update({ sort: field, order: query.sort === field && query.order === "desc" ? "asc" : "desc" });
  const num = (v?: string) => (v ? Number(v) : undefined);
  const options = (values?: number[], prefix = "") => (values ?? []).map((v) => ({ value: String(v), label: `${prefix}${v}` }));
  const activeFilters = Object.keys(query).filter((k) => !["sort", "order", "page", "page_size"].includes(k)).length;

  return (
    <Card>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-end gap-3">
          <form className="flex min-w-48 flex-col gap-1" onSubmit={(e) => { e.preventDefault(); update({ product_key: num(search.trim()) }); }}>
            <label htmlFor="product-search" className="text-xs font-medium text-muted-foreground">Product ID</label>
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden />
              <Input id="product-search" inputMode="numeric" placeholder="e.g. 54639" className="pl-8"
                value={search} onChange={(e) => setSearch(e.target.value.replace(/\D/g, ""))} />
            </div>
          </form>
          <FilterSelect label="Edition" value={query.edition ? String(query.edition) : undefined}
            options={options(lookups.data?.editions, "Edition ")} onChange={(v) => update({ edition: num(v) })} />
          <FilterSelect label="Department (L2)" value={query.hierarchy_level2 ? String(query.hierarchy_level2) : undefined}
            options={options(lookups.data?.hierarchy_level2)} onChange={(v) => update({ hierarchy_level2: num(v) })} />
          <FilterSelect label="Product type (L1)" value={query.hierarchy_level1 ? String(query.hierarchy_level1) : undefined}
            options={options(lookups.data?.hierarchy_level1)} onChange={(v) => update({ hierarchy_level1: num(v) })} />
          <FilterSelect label="Supplier" value={query.supplier ? String(query.supplier) : undefined}
            options={options(lookups.data?.suppliers)} onChange={(v) => update({ supplier: num(v) })} />
          <FilterSelect label="Season" value={query.season} onChange={(v) => update({ season: v })}
            options={[{ value: "spring_summer", label: "Spring/Summer" }, { value: "autumn_winter", label: "Autumn/Winter" }]} />
          {mode === "catalogue" && (
            <FilterSelect label="Outcome" value={query.discontinued} onChange={(v) => update({ discontinued: v })}
              options={[{ value: "discontinued", label: "Discontinued" }, { value: "retained", label: "Retained" },
                { value: "unknown", label: "Unknown (live)" }]} />
          )}
          <FilterSelect label="Risk band" value={query.risk_band} onChange={(v) => update({ risk_band: v })}
            options={["High", "Medium", "Low"].map((b) => ({ value: b, label: b }))} />
          <FilterSelect label="Review" value={query.review_status} onChange={(v) => update({ review_status: v })}
            options={[{ value: "none", label: "Not reviewed" }, { value: "pending", label: "Pending" },
              { value: "in_review", label: "In review" }, { value: "reviewed", label: "Reviewed" }, { value: "escalated", label: "Escalated" }]} />
          {activeFilters > 0 && (
            <Button variant="ghost" size="sm" onClick={() => { setSearch(""); update({ edition: undefined, product_key: undefined,
              supplier: undefined, hierarchy_level1: undefined, hierarchy_level2: undefined, season: undefined,
              discontinued: undefined, risk_band: undefined, review_status: undefined }); }}>
              <X className="size-3.5" /> Clear filters
            </Button>
          )}
        </div>

        {result.error ? <ErrorState error={result.error} onRetry={result.refetch} /> : result.isLoading ? <LoadingBlock rows={8} /> : (
          !result.data?.items.length ? (
            <EmptyState title="No products match these filters" description="Try removing a filter or choosing another edition." />
          ) : (
            <div className={cn("overflow-x-auto rounded-md border transition-opacity", result.isFetching && "opacity-70")}>
              <Table>
                <TableHeader>
                  <TableRow className="bg-muted/50">
                    <SortHeader label="Product" field="product_key" query={query} onSort={onSort} />
                    <SortHeader label="Edition" field="edition_number" query={query} onSort={onSort} />
                    <SortHeader label="Supplier" field="supplier_id" query={query} onSort={onSort} />
                    <TableHead>Dept · Type</TableHead>
                    {mode === "catalogue" && <TableHead>Season</TableHead>}
                    {mode === "catalogue" && <SortHeader label="Avg sales/wk" field="avg_actuals_per_week" query={query} onSort={onSort} className="text-right" />}
                    {mode === "catalogue" && <SortHeader label="Price" field="latest_price" query={query} onSort={onSort} className="text-right" />}
                    <SortHeader label="Probability" field="probability" query={query} onSort={onSort} className="text-right" />
                    <TableHead>Risk</TableHead>
                    <TableHead>Outcome</TableHead>
                    <TableHead>Review</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {result.data.items.map((p) => <ProductRow key={`${p.edition_number}-${p.product_key}`} p={p} mode={mode} />)}
                </TableBody>
              </Table>
            </div>
          )
        )}
        {result.data && (
          <Pagination page={query.page ?? 1} pageSize={query.page_size ?? 25} total={result.data.total}
            onPage={(page) => update({ page })} />
        )}
      </CardContent>
    </Card>
  );
}

function ProductRow({ p, mode }: { p: ProductListItem; mode: Mode }) {
  const href = `/products/${p.product_key}?edition=${p.edition_number}`;
  return (
    <TableRow>
      <TableCell className="font-medium">
        <Link href={href} className="text-primary hover:underline">{p.product_key}</Link>
      </TableCell>
      <TableCell className="tabular-nums">{p.edition_number}</TableCell>
      <TableCell className="tabular-nums">{p.supplier_id}</TableCell>
      <TableCell className="tabular-nums text-muted-foreground">{p.hierarchy_level2} · {p.hierarchy_level1}</TableCell>
      {mode === "catalogue" && <TableCell className="text-muted-foreground">{seasonLabel(p.season)}</TableCell>}
      {mode === "catalogue" && <TableCell className="text-right tabular-nums">{fmtInt(p.avg_actuals_per_week)}</TableCell>}
      {mode === "catalogue" && <TableCell className="text-right tabular-nums">{fmtMoney(p.latest_price)}</TableCell>}
      <TableCell className="text-right">
        {p.probability == null ? <span className="text-xs text-muted-foreground">—</span> : (
          <div className="ml-auto flex w-28 items-center justify-end gap-2">
            <div className="h-1.5 flex-1 rounded-full bg-muted" aria-hidden>
              <div className="h-1.5 rounded-full bg-[var(--viz-seq)]" style={{ width: `${Math.round(p.probability * 100)}%` }} />
            </div>
            <span className="w-9 text-right tabular-nums">{fmtPct(p.probability)}</span>
          </div>
        )}
      </TableCell>
      <TableCell><RiskBadge band={p.risk_band} /></TableCell>
      <TableCell><OutcomeBadge discontinued={p.discontinued} /></TableCell>
      <TableCell><ReviewStatusBadge status={p.review_status} /></TableCell>
    </TableRow>
  );
}
