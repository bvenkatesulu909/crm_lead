import type { Metadata } from "next";

import { SegmentForm } from "@/components/segment-form";
import { Card, ErrorAlert, Forbidden, PageHeader } from "@/components/ui";
import { toErrorInfo } from "@/lib/api-error";
import type { DirectoryUser } from "@/lib/api-types";
import { initialFormState } from "@/lib/form-state";
import { canWriteMarketing } from "@/lib/permissions";
import { apiFetch, getMe } from "@/lib/server/api";

import { createSegment } from "../actions";

export const metadata: Metadata = { title: "New segment" };

export default async function NewSegmentPage() {
  const me = await getMe();
  if (!canWriteMarketing(me)) return <Forbidden />;
  let people: DirectoryUser[];
  try {
    people = await apiFetch<DirectoryUser[]>("/users");
  } catch (error) {
    return (
      <ErrorAlert
        title="The form could not be loaded"
        error={toErrorInfo(error)}
      />
    );
  }
  const owners = people
    .filter((p) => p.assignable)
    .map((p) => ({ id: p.id, name: p.display_name }));
  return (
    <>
      <PageHeader
        title="New segment"
        description="Describe the audience. You can count who it reaches before saving."
      />
      <Card className="max-w-3xl p-6">
        <SegmentForm
          action={createSegment}
          initialState={initialFormState}
          owners={owners}
          cancelHref="/marketing/segments"
          submitLabel="Save segment"
        />
      </Card>
    </>
  );
}
