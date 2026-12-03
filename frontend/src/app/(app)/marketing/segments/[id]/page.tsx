import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { SegmentActions } from "@/components/segment-actions";
import { AudienceSummary } from "@/components/segment-views";
import { Card, Forbidden, SuccessAlert } from "@/components/ui";
import { ApiError } from "@/lib/api-error";
import { formatDate, formatDateTime } from "@/lib/format";
import { canWriteMarketing } from "@/lib/permissions";
import type { Segment } from "@/lib/segments";
import { apiFetch, getMe } from "@/lib/server/api";

import { archiveSegment } from "../actions";

export const metadata: Metadata = { title: "Segment" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const DONE: Record<string, string> = {
  created: "The segment was saved.",
  updated: "Your changes were saved.",
  archived: "The segment was archived.",
};

export default async function SegmentPage({
  params,
  searchParams,
}: PageProps<"/marketing/segments/[id]">) {
  const [{ id }, query] = await Promise.all([params, searchParams]);
  if (!UUID.test(id)) notFound();
  const me = await getMe();
  if (!canWriteMarketing(me)) return <Forbidden />;
  let segment: Segment;
  try {
    segment = await apiFetch<Segment>(`/marketing/segments/${id}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    if (error instanceof ApiError && error.status === 403) return <Forbidden />;
    throw error;
  }
  const done = typeof query.done === "string" ? DONE[query.done] : undefined;
  const archived = segment.archived_at !== null;

  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-4 text-sm">
        <Link href="/marketing/segments" className="font-medium text-brand-700 hover:underline">
          ← Segments
        </Link>
      </nav>
      {done && <div className="mb-4"><SuccessAlert>{done}</SuccessAlert></div>}
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{segment.name}</h1>
          {archived && (
            <p className="mt-2 inline-flex rounded-full bg-slate-200 px-2.5 py-0.5 text-xs font-medium text-slate-600">
              Archived
            </p>
          )}
        </div>
        <SegmentActions
          key={segment.version}
          id={segment.id}
          archived={archived}
          canWrite
          archive={archiveSegment.bind(null, segment.id, segment.version)}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <h2 className="border-b border-slate-200 px-5 py-4 text-base font-semibold text-slate-900">Conditions</h2>
            <ul className="list-disc space-y-1 px-9 py-4 text-sm text-slate-800">
              {segment.summary.map((line) => <li key={line}>{line}</li>)}
            </ul>
            {segment.description && (
              // Plain text only: React escapes it, and line breaks are kept.
              <p className="whitespace-pre-line border-t border-slate-100 px-5 py-4 text-sm text-slate-700">{segment.description}</p>
            )}
          </Card>
        </div>
        <div className="space-y-6">
          {segment.audience && (
            <Card className="p-5">
              <AudienceSummary counts={segment.audience} />
            </Card>
          )}
          <Card>
            <h2 className="border-b border-slate-200 px-5 py-4 text-base font-semibold text-slate-900">Details</h2>
            <dl className="space-y-3 px-5 py-4 text-sm">
              <div><dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Campaigns</dt><dd className="mt-0.5"><Link href={`/marketing/campaigns?segment=${segment.id}`} className="text-brand-700 hover:underline">Campaigns using this segment</Link></dd></div>
              <div><dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Created</dt><dd className="mt-0.5 text-slate-900">{formatDateTime(segment.created_at)}</dd></div>
              <div><dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Last changed</dt><dd className="mt-0.5 text-slate-900">{formatDateTime(segment.updated_at)}</dd></div>
              {segment.archived_at && <div><dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Archived</dt><dd className="mt-0.5 text-slate-900">{formatDate(segment.archived_at)}</dd></div>}
            </dl>
          </Card>
        </div>
      </div>
    </>
  ); // prettier-ignore
}
