import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { TemplateForm } from "@/components/template-form";
import { Card, Forbidden, PageHeader } from "@/components/ui";
import { ApiError } from "@/lib/api-error";
import type {
  EmailTemplate,
  Placeholder,
  TemplatePreview,
} from "@/lib/api-types";
import { isUuid } from "@/lib/communications";
import { initialFormState } from "@/lib/form-state";
import { canManageEmailTemplates } from "@/lib/permissions";
import { apiFetch, getMe } from "@/lib/server/api";

import { updateTemplate } from "../../actions";

export const metadata: Metadata = { title: "Edit e-mail template" };

async function loadTemplate(id: string): Promise<EmailTemplate | "forbidden"> {
  if (!isUuid(id)) notFound();
  try {
    return await apiFetch<EmailTemplate>(`/communications/templates/${id}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    if (error instanceof ApiError && error.status === 403) return "forbidden";
    throw error;
  }
}

export default async function EditTemplatePage({
  params,
}: PageProps<"/communications/templates/[id]">) {
  const { id } = await params;
  const me = await getMe();
  if (!canManageEmailTemplates(me)) return <Forbidden />;
  const [template, placeholders] = await Promise.all([
    loadTemplate(id),
    apiFetch<Placeholder[]>("/communications/placeholders"),
  ]);
  if (template === "forbidden") return <Forbidden />;
  // The saved version filled with sample values (a read: nothing is stored or sent).
  const preview = await apiFetch<TemplatePreview>(
    `/communications/templates/${template.id}/preview`,
    { method: "POST", body: "{}" },
  ).catch(() => null);

  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-4 text-sm">
        <Link href="/communications/templates" className="font-medium text-brand-700 hover:underline">← E-mail templates</Link>
      </nav>
      <PageHeader
        title={`Edit ${template.name}`}
        description={template.is_active ? undefined : "This template is inactive: agents don't see it."}
      />
      <TemplateForm
        action={updateTemplate.bind(null, template.id, template.version)}
        initialState={initialFormState}
        template={template}
        placeholders={placeholders}
        submitLabel="Save changes"
      />
      <Card className="mt-6 p-5" aria-labelledby="preview-heading">
        <h2 id="preview-heading" className="text-base font-semibold text-slate-900">Preview</h2>
        {preview ? (
          <div className="mt-2 text-sm">
            <p className="text-xs text-slate-600">The saved version with sample values. Nothing is sent.</p>
            <div className="mt-3 rounded-md bg-slate-50 p-4">
              <p className="break-words font-medium text-slate-900">Subject: {preview.subject}</p>
              <p className="mt-3 whitespace-pre-line break-words text-slate-700">{preview.body}</p>
            </div>
          </div>
        ) : (
          <p role="status" className="mt-2 text-sm text-slate-600">The preview could not be loaded.</p>
        )}
      </Card>
    </>
  ); // prettier-ignore
}
