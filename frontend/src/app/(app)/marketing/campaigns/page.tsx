import type { Metadata } from "next";
import Link from "next/link";

import { CampaignStatusBadge } from "@/components/campaign-view";
import { Pagination } from "@/components/pagination";
import {
  ButtonLink,
  Card,
  EmptyState,
  ErrorAlert,
  Forbidden,
  PageHeader,
  buttonClass,
} from "@/components/ui";
import { ApiError, toErrorInfo } from "@/lib/api-error";
import { formatDate } from "@/lib/format";
import {
  CAMPAIGN_STATUSES,
  CAMPAIGN_STATUS_LABELS,
  campaignPeriod,
  channelLabel,
  type CampaignPage,
  type CampaignSummary,
} from "@/lib/marketing";
import { canReadMarketing, canWriteMarketing } from "@/lib/permissions";
import { apiFetch, getMe } from "@/lib/server/api";

export const metadata: Metadata = { title: "Campaigns" };

const PAGE_SIZE = 25;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const field =
  "mt-1 block w-full rounded-md border-0 bg-white px-3 py-2 text-sm text-slate-900 ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand-600";

export default async function CampaignsPage({
  searchParams,
}: PageProps<"/marketing/campaigns">) {
  const raw = await searchParams;
  const one = (v: string | string[] | undefined) =>
    (Array.isArray(v) ? v[0] : v) ?? "";
  const me = await getMe();
  if (!canReadMarketing(me)) return <Forbidden />;
  const manager = canWriteMarketing(me);

  const q = one(raw.q).trim().slice(0, 120);
  // Agents only ever see active campaigns, so the status filter is for managers.
  const status =
    manager &&
    (CAMPAIGN_STATUSES as readonly string[]).includes(one(raw.status))
      ? one(raw.status)
      : "";
  const channel = /^[a-z_]{2,30}$/.test(one(raw.channel))
    ? one(raw.channel)
    : "";
  // Campaigns that use one segment: for people who may see segments (agents never filter by one).
  const segment =
    manager && UUID.test(one(raw.segment)) ? one(raw.segment) : "";
  const pageNumber = Math.min(
    Math.max(Number.parseInt(one(raw.page), 10) || 1, 1),
    5000,
  );
  const query = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String((pageNumber - 1) * PAGE_SIZE),
  });
  if (q) query.set("q", q);
  if (status) query.set("status", status);
  if (channel) query.set("channel", channel);
  if (segment) query.set("segment_id", segment);

  let data: CampaignPage;
  let summary: CampaignSummary;
  try {
    [data, summary] = await Promise.all([
      apiFetch<CampaignPage>(`/marketing/campaigns?${query}`),
      apiFetch<CampaignSummary>("/marketing/summary"),
    ]);
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return <Forbidden />;
    return (
      <ErrorAlert
        title="Campaigns could not be loaded"
        error={toErrorInfo(error)}
      />
    );
  }
  const href = (page: number) => {
    const p = new URLSearchParams();
    if (q) p.set("q", q);
    if (status) p.set("status", status);
    if (channel) p.set("channel", channel);
    if (segment) p.set("segment", segment);
    if (page > 1) p.set("page", String(page));
    return p.toString() ? `/marketing/campaigns?${p}` : "/marketing/campaigns";
  };
  const filtered = Boolean(q || status || channel || segment);

  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-4 text-sm">
        <Link href="/marketing" className="font-medium text-brand-700 hover:underline">
          ← Marketing
        </Link>
      </nav>
      <PageHeader
        title="Campaigns"
        description={
          manager
            ? "Every campaign of your organisation."
            : "The campaigns that are running now."
        }
        actions={
          manager && <ButtonLink href="/marketing/campaigns/new">New campaign</ButtonLink>
        }
      />
      {segment && (
        <p className="mb-4 text-sm text-slate-700">
          Showing the campaigns that use one segment.{" "}
          <Link href="/marketing/campaigns" className="font-medium text-brand-700 hover:underline">
            Show all campaigns
          </Link>
        </p>
      )}
      <Card>
        <form role="search" aria-label="Filter campaigns" className="grid gap-4 px-5 py-4 sm:grid-cols-[2fr_1fr_1fr_auto]">
          <div>
            <label htmlFor="campaign-q" className="text-sm font-medium text-slate-700">Search</label>
            <input id="campaign-q" name="q" type="search" defaultValue={q} maxLength={120} placeholder="Campaign name" className={field} />
          </div>
          {manager ? (
            <div>
              <label htmlFor="campaign-status" className="text-sm font-medium text-slate-700">Status</label>
              <select id="campaign-status" name="status" defaultValue={status} className={field}>
                <option value="">All (not archived)</option>
                {CAMPAIGN_STATUSES.map((s) => <option key={s} value={s}>{CAMPAIGN_STATUS_LABELS[s]}</option>)}
              </select>
            </div>
          ) : (
            <div className="self-end pb-2 text-sm text-slate-600">Showing active campaigns</div>
          )}
          <div>
            <label htmlFor="campaign-channel" className="text-sm font-medium text-slate-700">Channel</label>
            <select id="campaign-channel" name="channel" defaultValue={channel} className={field}>
              <option value="">All channels</option>
              {summary.channels.map((c) => <option key={c.code} value={c.code}>{channelLabel(c.code)}</option>)}
            </select>
          </div>
          <div className="flex items-end gap-2">
            <button type="submit" className={buttonClass("primary")}>Apply</button>
            {filtered && <Link href="/marketing/campaigns" className={buttonClass("secondary")}>Clear</Link>}
          </div>
        </form>
        <div className="border-t border-slate-200">
          {data.items.length === 0 ? (
            <EmptyState
              title={filtered ? "No campaigns match" : "No campaigns yet"}
              description={filtered ? "Try other filters." : manager ? "Create the first campaign as a draft." : "Active campaigns will show up here."}
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <caption className="sr-only">Campaigns, page {pageNumber}</caption>
                <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-600">
                  <tr>
                    <th scope="col" className="px-5 py-3">Campaign</th>
                    <th scope="col" className="px-5 py-3">Status</th>
                    <th scope="col" className="hidden px-5 py-3 md:table-cell">Channel</th>
                    <th scope="col" className="hidden px-5 py-3 lg:table-cell">Period</th>
                    {manager && <th scope="col" className="hidden px-5 py-3 xl:table-cell">Audience</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.items.map((c) => (
                    <tr key={c.id}>
                      <td className="px-5 py-3">
                        <Link href={`/marketing/campaigns/${c.id}`} className="font-medium text-brand-700 hover:underline">{c.name}</Link>
                      </td>
                      <td className="px-5 py-3"><CampaignStatusBadge status={c.status} /></td>
                      <td className="hidden px-5 py-3 text-slate-700 md:table-cell">{channelLabel(c.channel)}</td>
                      <td className="hidden px-5 py-3 text-slate-700 lg:table-cell">{campaignPeriod(c, formatDate)}</td>
                      {manager && (
                        <td className="hidden px-5 py-3 text-slate-700 xl:table-cell">
                          {c.segment_name ? `${c.segment_name}${c.segment_archived ? " (archived)" : ""}` : "—"}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Pagination total={data.total} page={pageNumber} pageSize={PAGE_SIZE} hrefForPage={href} />
        </div>
      </Card>
    </>
  ); // prettier-ignore
}
