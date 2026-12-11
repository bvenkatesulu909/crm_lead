import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { SegmentForm } from "@/components/segment-form";
import { Card, Forbidden, PageHeader } from "@/components/ui";
import { ApiError } from "@/lib/api-error";
import type { DirectoryUser } from "@/lib/api-types";
import { initialFormState } from "@/lib/form-state";
import { canWriteMarketing } from "@/lib/permissions";
import { unknownConditions, type Segment } from "@/lib/segments";
import { apiFetch, getMe } from "@/lib/server/api";

import { updateSegment } from "../../actions";

export const metadata: Metadata = { title: "Edit segment" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function EditSegmentPage({
  params,
}: PageProps<"/marketing/segments/[id]/edit">) {
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  const me = await getMe();
  if (!canWriteMarketing(me)) return <Forbidden />;
  let segment: Segment;
  let people: DirectoryUser[];
  try {
    [segment, people] = await Promise.all([
      apiFetch<Segment>(`/marketing/segments/${id}`),
      apiFetch<DirectoryUser[]>("/users"),
    ]);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    if (error instanceof ApiError && error.status === 403) return <Forbidden />;
    throw error;
  }
  // An archived segment is final (the API refuses the change as well).
  if (segment.archived_at !== null)
    return (
      <Card className="max-w-2xl p-6 text-sm text-slate-700">
        <p>An archived segment can no longer be changed.</p>
        <p className="mt-3">
          <Link
            href={`/marketing/segments/${segment.id}`}
            className="text-brand-700 hover:underline"
          >
            Back to the segment
          </Link>
        </p>
      </Card>
    );
  // Saving would drop a condition this screen does not know, and reach more people.
  if (unknownConditions(segment.conditions).length > 0)
    return (
      <Card className="max-w-2xl p-6 text-sm text-slate-700">
        <p>
          This segment uses a condition that cannot be edited on this screen.
          Saving it here would remove that condition and reach more people.
        </p>
        <p className="mt-3">
          <Link
            href={`/marketing/segments/${segment.id}`}
            className="text-brand-700 hover:underline"
          >
            Back to the segment
          </Link>
        </p>
      </Card>
    );
  const owners = people
    .filter((p) => p.assignable)
    .map((p) => ({ id: p.id, name: p.display_name }));
  return (
    <>
      <PageHeader title="Edit segment" description={segment.name} />
      <Card className="max-w-3xl p-6">
        <SegmentForm
          action={updateSegment.bind(null, segment.id, segment.version)}
          initialState={initialFormState}
          segment={segment}
          owners={owners}
          cancelHref={`/marketing/segments/${segment.id}`}
          submitLabel="Save changes"
        />
      </Card>
    </>
  ); // prettier-ignore
}
