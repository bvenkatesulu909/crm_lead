import type { Metadata } from "next";
import Link from "next/link";

import { Pagination } from "@/components/pagination";
import {
  ButtonLink,
  Card,
  EmptyState,
  ErrorAlert,
  Forbidden,
  PageHeader,
  cx,
} from "@/components/ui";
import { ApiError, toErrorInfo } from "@/lib/api-error";
import { formatDate } from "@/lib/format";
import { canWriteMarketing } from "@/lib/permissions";
import type { SegmentPage } from "@/lib/segments";
import { apiFetch, getMe } from "@/lib/server/api";

export const metadata: Metadata = { title: "Segments" };

const PAGE_SIZE = 25;

export default async function SegmentsPage({
  searchParams,
}: PageProps<"/marketing/segments">) {
  const raw = await searchParams;
  const one = (v: string | string[] | undefined) =>
    (Array.isArray(v) ? v[0] : v) ?? "";
  const me = await getMe();
  // Segments are for people who may change campaigns; the API refuses everyone else as well.
  if (!canWriteMarketing(me)) return <Forbidden />;
  const archived = one(raw.archived) === "1";
  const pageNumber = Math.min(
    Math.max(Number.parseInt(one(raw.page), 10) || 1, 1),
    5000,
  );
  const query = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String((pageNumber - 1) * PAGE_SIZE),
  });
  if (archived) query.set("archived_only", "true");

  let data: SegmentPage;
  try {
    data = await apiFetch<SegmentPage>(`/marketing/segments?${query}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return <Forbidden />;
    return (
      <ErrorAlert
        title="Segments could not be loaded"
        error={toErrorInfo(error)}
      />
    );
  }
  const items = data.items;
  const href = (page: number) => {
    const p = new URLSearchParams();
    if (archived) p.set("archived", "1");
    if (page > 1) p.set("page", String(page));
    return p.toString() ? `/marketing/segments?${p}` : "/marketing/segments";
  };
  const tab = (isArchived: boolean, label: string) => (
    <Link
      href={
        isArchived ? "/marketing/segments?archived=1" : "/marketing/segments"
      }
      aria-current={archived === isArchived ? "page" : undefined}
      className={cx(
        "rounded-md px-3 py-1.5 text-sm font-medium",
        archived === isArchived
          ? "bg-brand-600 text-white"
          : "text-slate-700 ring-1 ring-inset ring-slate-300 hover:bg-slate-50",
      )}
    >
      {label}
    </Link>
  );

  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-4 text-sm">
        <Link href="/marketing" className="font-medium text-brand-700 hover:underline">
          ← Marketing
        </Link>
      </nav>
      <PageHeader
        title="Segments"
        description="Saved audiences of contacts. Only people with an e-mail address who agreed to e-mail are ever reached."
        actions={<ButtonLink href="/marketing/segments/new">New segment</ButtonLink>}
      />
      <div className="mb-4 flex gap-2" role="group" aria-label="Show">
        {tab(false, "Segments")}
        {tab(true, "Archived")}
      </div>
      <Card>
        {items.length === 0 ? (
          <EmptyState
            title={archived ? "No archived segments" : "No segments yet"}
            description={archived ? undefined : "Save the first audience, for example the Telugu-speaking contacts of one salesperson."}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <caption className="sr-only">Segments, page {pageNumber}</caption>
              <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-600">
                <tr>
                  <th scope="col" className="px-5 py-3">Segment</th>
                  <th scope="col" className="hidden px-5 py-3 md:table-cell">Conditions</th>
                  <th scope="col" className="hidden px-5 py-3 lg:table-cell">Changed</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((s) => (
                  <tr key={s.id}>
                    <td className="px-5 py-3">
                      <Link href={`/marketing/segments/${s.id}`} className="font-medium text-brand-700 hover:underline">{s.name}</Link>
                      {s.description && <p className="max-w-md truncate text-xs text-slate-600">{s.description}</p>}
                    </td>
                    <td className="hidden px-5 py-3 text-slate-700 md:table-cell">
                      {/* The first line (address + consent) is true for every segment, so skip it. */}
                      {s.summary.slice(1).join(" · ") || "No extra conditions"}
                    </td>
                    <td className="hidden px-5 py-3 text-slate-700 lg:table-cell">{formatDate(s.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pagination total={data.total} page={pageNumber} pageSize={PAGE_SIZE} hrefForPage={href} />
      </Card>
    </>
  ); // prettier-ignore
}
