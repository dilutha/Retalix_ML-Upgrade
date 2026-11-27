"use client";

import { useState } from "react";
import { toast } from "sonner";

import { FilterSelect } from "@/components/common/filter-select";
import { ErrorState, LoadingBlock, PageHeader, Pagination } from "@/components/common/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError } from "@/lib/api/client";
import { useAuditLogs, useMe, useUpdateUser, useUsers } from "@/lib/api/hooks";
import type { Role } from "@/lib/api/types";
import { fmtDate, titleCase } from "@/lib/format";

const ROLES: { value: Role; label: string; description: string }[] = [
  { value: "admin", label: "Administrator", description: "Manages users, roles and system settings" },
  { value: "planner", label: "Retail planner", description: "Reviews products and records decisions" },
  { value: "analyst", label: "Data analyst", description: "Model performance and data analysis" },
  { value: "viewer", label: "Viewer", description: "Read-only access to catalogue and risk" },
];

export function AdminView() {
  const { data: me } = useMe();
  const users = useUsers();
  const update = useUpdateUser();
  const [entity, setEntity] = useState<string | undefined>();
  const [page, setPage] = useState(1);
  const audit = useAuditLogs({ entity_type: entity, page, page_size: 20 });

  async function change(id: string, body: { role?: Role; is_active?: boolean }) {
    try {
      await update.mutateAsync({ id, ...body });
      toast.success("User updated");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "The change was refused.");
    }
  }

  return (
    <>
      <PageHeader title="Administration" description="Users sign in with Supabase Auth. Roles here control what the API and database Row Level Security allow." />
      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-semibold">Users and roles</CardTitle>
          <CardDescription className="text-xs">{ROLES.map((r) => `${r.label}: ${r.description}`).join(" · ")}</CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          {users.error ? <ErrorState error={users.error} /> : !users.data ? <LoadingBlock /> : (
            <Table>
              <TableHeader><TableRow><TableHead>User</TableHead><TableHead>Role</TableHead><TableHead>Active</TableHead><TableHead>Joined</TableHead></TableRow></TableHeader>
              <TableBody>
                {users.data.map((u) => {
                  const self = u.id === me?.id;
                  return (
                    <TableRow key={u.id}>
                      <TableCell><span className="block font-medium">{u.full_name ?? "—"}</span><span className="text-xs text-muted-foreground">{u.email}</span></TableCell>
                      <TableCell className="w-56">
                        <FilterSelect label={`Role for ${u.email}`} className="flex flex-col [&>span]:sr-only" value={u.role ?? undefined}
                          allLabel="No role" options={ROLES.map((r) => ({ value: r.value, label: r.label }))}
                          onChange={(v) => v && v !== u.role && !self && change(u.id, { role: v as Role })} />
                        {self && <span className="text-[11px] text-muted-foreground">You cannot change your own role.</span>}
                      </TableCell>
                      <TableCell>
                        <Switch checked={u.is_active} disabled={self} aria-label={`${u.is_active ? "Deactivate" : "Activate"} ${u.email}`}
                          onCheckedChange={(checked) => change(u.id, { is_active: checked })} />
                      </TableCell>
                      <TableCell className="text-sm text-muted-foreground">{fmtDate(u.created_at)}</TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-semibold">Audit trail</CardTitle>
          <CardDescription className="text-xs">Written by database triggers; append-only.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <FilterSelect label="Entity" value={entity} onChange={(v) => { setEntity(v); setPage(1); }}
            options={["planner_reviews", "user_roles", "profiles", "model_versions"].map((e) => ({ value: e, label: titleCase(e) }))} />
          {audit.error ? <ErrorState error={audit.error} /> : !audit.data ? <LoadingBlock /> : (
            <>
              <div className="overflow-x-auto rounded-md border">
                <Table>
                  <TableHeader><TableRow><TableHead>When</TableHead><TableHead>Actor</TableHead><TableHead>Action</TableHead><TableHead>Entity</TableHead><TableHead>Change</TableHead></TableRow></TableHeader>
                  <TableBody>
                    {audit.data.items.map((a) => (
                      <TableRow key={a.id}>
                        <TableCell className="text-sm whitespace-nowrap">{fmtDate(a.created_at, true)}</TableCell>
                        <TableCell className="text-sm">{a.actor_email ?? "system"}</TableCell>
                        <TableCell className="text-sm capitalize">{a.action}</TableCell>
                        <TableCell className="text-sm">{titleCase(a.entity_type)} <span className="font-mono text-xs text-muted-foreground">{a.entity_id.slice(0, 8)}</span></TableCell>
                        <TableCell className="max-w-md truncate font-mono text-xs text-muted-foreground" title={JSON.stringify(a.after)}>{summariseChange(a.before, a.after)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
              <Pagination page={page} pageSize={20} total={audit.data.total} onPage={setPage} />
            </>
          )}
        </CardContent>
      </Card>
    </>
  );
}

export function summariseChange(before: Record<string, unknown> | null, after: Record<string, unknown> | null): string {
  if (!before) return "created";
  if (!after) return "deleted";
  const ignore = new Set(["updated_at", "granted_at"]);
  const changed = Object.keys(after).filter((k) => !ignore.has(k) && JSON.stringify(before[k]) !== JSON.stringify(after[k]));
  return changed.map((k) => `${k}: ${JSON.stringify(before[k])} → ${JSON.stringify(after[k])}`).join("; ") || "no field changes";
}
