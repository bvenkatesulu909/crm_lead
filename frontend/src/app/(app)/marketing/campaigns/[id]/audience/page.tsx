import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import {
  AddPeopleForm,
  RemoveMemberDialog,
  type Candidate,
} from "@/components/campaign-audience";
import { CampaignStatusBadge } from "@/components/campaign-view";
import { Pagination } from "@/components/pagination";
import {
  Card,
  EmptyState,
  ErrorAlert,
  Forbidden,
  PageHeader,
  SuccessAlert,
  buttonClass,
} from "@/components/ui";
import { ApiError, toErrorInfo, type ApiErrorInfo } from "@/lib/api-error";
import type { ContactPage, LeadPage } from "@/lib/api-types";
import {
  MEMBER_STATUSES,
  MEMBER_STATUS_LABELS,
  isAudienceEditable,
  isRemovable,
  reasonLabel,
  recordConsentText,
  type Campaign,
  type CampaignMemberPage,
  type ConsentCheck,
} from "@/lib/marketing";
import { canWriteMarketing } from "@/lib/permissions";
import { apiFetch, getMe } from "@/lib/server/api";

import { addMembers, removeMember } from "./actions";

export const metadata: Metadata = { title: "Campaign audience" };

const PAGE_SIZE = 25;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const field =
  "mt-1 block w-full rounded-md border-0 bg-white px-3 py-2 text-sm text-slate-900 ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand-600";

const fullName = (p: { first_name: string | null; last_name: string }) =>
  [p.first_name, p.last_name].filter(Boolean).join(" ");

/** One panel may fail without taking the whole page with it. */
async function attempt<T>(
  request: Promise<T>,
): Promise<{ data: T } | { error: ApiErrorInfo }> {
  try {
    return { data: await request };
  } catch (error) {
    if (error instanceof ApiError) return { error: toErrorInfo(error) };
    throw error; // a redirect to the sign-in page must pass through
  }
}

async function search(
  kind: "contact" | "lead",
  q: string,
): Promise<Candidate[]> {
  const query = new URLSearchParams({ q, limit: String(PAGE_SIZE) });
  const found =
    kind === "contact"
      ? await apiFetch<ContactPage>(`/contacts?${query}`)
      : await apiFetch<LeadPage>(`/leads?${query}`);
  return found.items.map((p) => ({
    id: p.id,
    name: fullName(p),
    email: p.email,
    consent: recordConsentText(p.email, p.email_consent),
  }));
}

export default async function CampaignAudiencePage({
  params,
  searchParams,
}: PageProps<"/marketing/campaigns/[id]/audience">) {
  const [{ id }, raw] = await Promise.all([params, searchParams]);
  if (!UUID.test(id)) notFound();
  const me = await getMe();
  if (!canWriteMarketing(me)) return <Forbidden />;

  const one = (v: string | string[] | undefined) =>
    (Array.isArray(v) ? v[0] : v) ?? "";
  const number = (v: string) =>
    Math.min(Math.max(Number.parseInt(v, 10) || 0, 0), 100_000);
  const kind = one(raw.kind) === "lead" ? "lead" : "contact";
  const q = one(raw.q).trim().slice(0, 100);
  const status = (MEMBER_STATUSES as readonly string[]).includes(
    one(raw.status),
  )
    ? one(raw.status)
    : "";
  const page = Math.min(Math.max(number(one(raw.page)), 1), 4000);
  const checkPage = Math.min(Math.max(number(one(raw.check)), 1), 4000);

  let campaign: Campaign;
  try {
    campaign = await apiFetch<Campaign>(`/marketing/campaigns/${id}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    if (error instanceof ApiError && error.status === 403) return <Forbidden />;
    throw error;
  }

  const memberQuery = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String((page - 1) * PAGE_SIZE),
  });
  if (status) memberQuery.set("status", status);
  const [members, check, candidates] = await Promise.all([
    attempt(
      apiFetch<CampaignMemberPage>(
        `/marketing/campaigns/${id}/members?${memberQuery}`,
      ),
    ),
    attempt(
      apiFetch<ConsentCheck>(
        `/marketing/campaigns/${id}/consent-check?limit=${PAGE_SIZE}&offset=${(checkPage - 1) * PAGE_SIZE}`,
      ),
    ),
    q && isAudienceEditable(campaign.status) ? attempt(search(kind, q)) : null,
  ]);

  const editable = isAudienceEditable(campaign.status);
  const here = `/marketing/campaigns/${campaign.id}/audience`;
  const href = (pages: { page?: number; check?: number }) => {
    const p = new URLSearchParams();
    if (status) p.set("status", status);
    if ((pages.page ?? page) > 1) p.set("page", String(pages.page ?? page));
    if ((pages.check ?? checkPage) > 1)
      p.set("check", String(pages.check ?? checkPage));
    return p.toString() ? `${here}?${p}` : here;
  };
  const done =
    one(raw.done) === "removed"
      ? "Removed from the campaign."
      : one(raw.done) === "added"
        ? `Added: ${number(one(raw.added))}. Added again: ${number(one(raw.restored))}. Already in the campaign: ${number(one(raw.already))}.`
        : null;

  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-4 text-sm">
        <Link href={`/marketing/campaigns/${campaign.id}`} className="font-medium text-brand-700 hover:underline">
          ← {campaign.name}
        </Link>
      </nav>
      <PageHeader title="Campaign audience" description="Choose who belongs to this campaign. Nothing is sent from this page." />
      <div className="mb-4 flex items-center gap-3 text-sm text-slate-600">
        <CampaignStatusBadge status={campaign.status} />
        {!editable && "People can only be added or removed while a campaign is a draft or scheduled."}
      </div>
      {done && <div className="mb-4"><SuccessAlert>{done}</SuccessAlert></div>}
      {campaign.status === "scheduled" && (
        <p role="note" className="mb-4 rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          This campaign is approved. Adding or removing anybody sends it back to draft, and it must be approved again.
        </p>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {editable && (
          <Card className="space-y-4 p-5">
            <h2 className="text-base font-semibold text-slate-900">Add people</h2>
            <form role="search" aria-label="Find people" className="grid gap-3 sm:grid-cols-[1fr_2fr_auto]">
              <div>
                <label htmlFor="audience-kind" className="text-sm font-medium text-slate-700">Look in</label>
                <select id="audience-kind" name="kind" defaultValue={kind} className={field}>
                  <option value="contact">Contacts</option>
                  <option value="lead">Leads</option>
                </select>
              </div>
              <div>
                <label htmlFor="audience-q" className="text-sm font-medium text-slate-700">Name or e-mail</label>
                <input id="audience-q" name="q" type="search" required maxLength={100} defaultValue={q} className={field} />
              </div>
              <div className="flex items-end">
                <button type="submit" className={buttonClass("secondary")}>Search</button>
              </div>
            </form>
            {candidates === null ? (
              <p className="text-sm text-slate-600">Search to find people to add.</p>
            ) : "error" in candidates ? (
              <ErrorAlert title="The search did not work" error={candidates.error} />
            ) : candidates.data.length === 0 ? (
              <EmptyState title="Nobody found" description="Try another name or e-mail address." />
            ) : (
              <>
                {candidates.data.length === PAGE_SIZE && <p className="text-xs text-slate-600">Only the first {PAGE_SIZE} are shown. Search for something more exact.</p>}
                <AddPeopleForm key={`${kind}:${q}`} action={addMembers.bind(null, campaign.id)} kind={kind} people={candidates.data} />
              </>
            )}
          </Card>
        )}

        <Card className={editable ? "" : "lg:col-span-2"} aria-labelledby="members-heading">
          <div className="flex flex-wrap items-end justify-between gap-3 px-5 py-4">
            <h2 id="members-heading" className="text-base font-semibold text-slate-900">Added by hand</h2>
            <form aria-label="Filter members" className="flex items-end gap-2">
              <div>
                <label htmlFor="member-status" className="text-sm font-medium text-slate-700">Status</label>
                <select id="member-status" name="status" defaultValue={status} className={field}>
                  <option value="">All</option>
                  {MEMBER_STATUSES.map((s) => <option key={s} value={s}>{MEMBER_STATUS_LABELS[s]}</option>)}
                </select>
              </div>
              <button type="submit" className={buttonClass("secondary")}>Apply</button>
            </form>
          </div>
          <div className="border-t border-slate-200">
            {"error" in members ? (
              <div className="p-5"><ErrorAlert title="The list could not be loaded" error={members.error} /></div>
            ) : members.data.items.length === 0 ? (
              <EmptyState title={status ? "No members match" : "No members yet"} description={status ? "Try another status." : "People you add appear here. A chosen segment is counted on its own."} />
            ) : (
              <ul className="divide-y divide-slate-100">
                {members.data.items.map((m) => {
                  const name = m.name ?? "Record not available";
                  return (
                    <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-sm">
                      <div>
                        {m.name ? (
                          <Link href={m.contact_id ? `/contacts/${m.contact_id}` : `/leads/${m.lead_id}`} className="font-medium text-brand-700 hover:underline">{name}</Link>
                        ) : (
                          <span className="text-slate-600">{name}</span>
                        )}
                        <p className="text-xs text-slate-600">
                          {m.contact_id ? "Contact" : "Lead"} · {MEMBER_STATUS_LABELS[m.status] ?? m.status}
                          {m.skip_reason && ` · ${reasonLabel(m.skip_reason)}`}
                        </p>
                      </div>
                      {editable && isRemovable(m.status) && (
                        <RemoveMemberDialog action={removeMember.bind(null, campaign.id, m.id)} name={name} status={m.status} />
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
            {"data" in members && <Pagination total={members.data.total} page={page} pageSize={PAGE_SIZE} hrefForPage={(n) => href({ page: n })} />}
          </div>
        </Card>

        <Card className="lg:col-span-2" aria-labelledby="check-heading">
          <div className="px-5 py-4">
            <h2 id="check-heading" className="text-base font-semibold text-slate-900">Who could be e-mailed today</h2>
            <p className="mt-1 text-sm text-slate-600">
              The people added above and the people the campaign&apos;s segment finds now, each counted once. Checked again before anything is ever sent.
            </p>
          </div>
          <div className="border-t border-slate-200">
            {"error" in check ? (
              <div className="p-5"><ErrorAlert title="The check could not be made" error={check.error} /></div>
            ) : check.data.total === 0 ? (
              <EmptyState title="Nobody to check yet" description="Add people, or choose a segment for the campaign." />
            ) : (
              <>
                <p className="px-5 py-3 text-sm text-slate-900">
                  <span className="text-2xl font-semibold" data-testid="reachable">{check.data.reachable}</span>{" "}
                  of {check.data.total} can be e-mailed.
                  {Object.entries(check.data.reasons).filter(([, n]) => n > 0).map(([code, n]) => (
                    <span key={code} className="ml-3 inline-block text-slate-600">{reasonLabel(code)}: {n}</span>
                  ))}
                </p>
                <ul className="divide-y divide-slate-100 border-t border-slate-100">
                  {check.data.items.map((p) => (
                    <li key={p.contact_id ?? p.lead_id} className="flex flex-wrap justify-between gap-2 px-5 py-2 text-sm">
                      <span className="text-slate-900">{p.name ?? "Record not available"} <span className="text-xs text-slate-500">({p.contact_id ? "contact" : "lead"})</span></span>
                      <span className={p.reachable ? "font-medium text-emerald-700" : "text-slate-600"}>
                        {p.reachable ? "Can be e-mailed" : reasonLabel(p.reason ?? "no_record")}
                      </span>
                    </li>
                  ))}
                </ul>
                <Pagination total={check.data.total} page={checkPage} pageSize={PAGE_SIZE} hrefForPage={(n) => href({ check: n })} />
              </>
            )}
          </div>
        </Card>
      </div>
    </>
  ); // prettier-ignore
}
