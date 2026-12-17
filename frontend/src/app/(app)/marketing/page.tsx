import type { Metadata } from "next";
import Link from "next/link";

import { CampaignStatusBadge } from "@/components/campaign-view";
import {
  ButtonLink,
  Card,
  EmptyState,
  ErrorAlert,
  Forbidden,
  PageHeader,
} from "@/components/ui";
import { ApiError, toErrorInfo } from "@/lib/api-error";
import { formatDate } from "@/lib/format";
import {
  CAMPAIGN_STATUSES,
  CAMPAIGN_STATUS_HINTS,
  CAMPAIGN_STATUS_LABELS,
  campaignPeriod,
  channelLabel,
  type CampaignPage,
  type CampaignSummary,
} from "@/lib/marketing";
import {
  canArchiveMarketing,
  canManageEmailTemplates,
  canReadMarketing,
  canWriteMarketing,
} from "@/lib/permissions";
import { apiFetch, getMe } from "@/lib/server/api";

export const metadata: Metadata = { title: "Marketing" };

export default async function MarketingPage() {
  const me = await getMe();
  if (!canReadMarketing(me)) return <Forbidden />;
  const manager = canWriteMarketing(me);
  const admin = canArchiveMarketing(me);

  let summary: CampaignSummary;
  let recent: CampaignPage;
  try {
    // The API decides what this person may see: agents only ever get active campaigns.
    [summary, recent] = await Promise.all([
      apiFetch<CampaignSummary>("/marketing/summary"),
      apiFetch<CampaignPage>("/marketing/campaigns?limit=5"),
    ]);
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return <Forbidden />;
    return (
      <>
        <PageHeader title="Marketing" />
        <ErrorAlert
          title="Marketing could not be loaded"
          error={toErrorInfo(error)}
        />
      </>
    );
  }
  // Managers see every state; agents only active campaigns, so only that tile is shown to them.
  const tiles = manager
    ? CAMPAIGN_STATUSES.filter((s) => s !== "archived")
    : (["active"] as const);

  return (
    <>
      <PageHeader
        title="Marketing"
        description={
          manager
            ? "Plan campaigns and follow where each one stands."
            : "The campaigns that are running now."
        }
        actions={
          manager && (
            <ButtonLink href="/marketing/campaigns/new">New campaign</ButtonLink>
          )
        }
      />

      <section aria-label="Campaigns by status" className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {manager && (
          <Card className="p-4">
            <Link href="/marketing/campaigns" className="block rounded-md focus-visible:outline-2 focus-visible:outline-brand-600">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">All campaigns</p>
              <p className="mt-1 text-3xl font-semibold text-slate-900">{summary.total}</p>
              <p className="mt-1 text-xs text-slate-600">Every state, archived ones included.</p>
            </Link>
          </Card>
        )}
        {tiles.map((status) => (
          <Card key={status} className="p-4">
            <Link
              href={`/marketing/campaigns?status=${status}`}
              className="block rounded-md focus-visible:outline-2 focus-visible:outline-brand-600"
            >
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                {CAMPAIGN_STATUS_LABELS[status]}
              </p>
              <p className="mt-1 text-3xl font-semibold text-slate-900">
                {summary.by_status[status] ?? 0}
              </p>
              <p className="mt-1 text-xs text-slate-600">
                {CAMPAIGN_STATUS_HINTS[status]}
              </p>
            </Link>
          </Card>
        ))}
      </section>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
            <h2 className="text-base font-semibold text-slate-900">
              {manager ? "Latest campaigns" : "Running campaigns"}
            </h2>
            <Link
              href="/marketing/campaigns"
              className="text-sm font-medium text-brand-700 hover:underline"
            >
              All campaigns
            </Link>
          </div>
          {recent.items.length === 0 ? (
            <EmptyState
              title={manager ? "No campaigns yet" : "Nothing is running"}
              description={
                manager
                  ? "Create the first campaign as a draft."
                  : "Active campaigns will show up here."
              }
            />
          ) : (
            <ul className="divide-y divide-slate-100">
              {recent.items.map((c) => (
                <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-sm">
                  <div>
                    <Link
                      href={`/marketing/campaigns/${c.id}`}
                      className="font-medium text-brand-700 hover:underline"
                    >
                      {c.name}
                    </Link>
                    <p className="text-xs text-slate-600">
                      {channelLabel(c.channel)} · {campaignPeriod(c, formatDate)}
                    </p>
                  </div>
                  <CampaignStatusBadge status={c.status} />
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <h2 className="border-b border-slate-200 px-5 py-4 text-base font-semibold text-slate-900">
            Channels
          </h2>
          <ul className="divide-y divide-slate-100">
            {summary.channels.map((c) => (
              <li key={c.code} className="flex items-center justify-between px-5 py-3 text-sm">
                <span className="text-slate-900">{channelLabel(c.code)}</span>
                <span className={c.available ? "font-medium text-emerald-700" : "text-slate-500"}>
                  {c.available ? "Available" : "Coming soon"}
                </span>
              </li>
            ))}
          </ul>
          <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-600">
            Campaigns are planned here. Nothing is sent to customers in this version.
          </p>
        </Card>
        {manager && (
          <Card className="lg:col-span-3">
            <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">Audience segments</h2>
                <p className="text-sm text-slate-600">
                  Saved groups of contacts for later campaigns. Only people with an e-mail address who agreed to e-mail are ever reached.
                </p>
              </div>
              <ButtonLink href="/marketing/segments" variant="secondary">Open segments</ButtonLink>
            </div>
          </Card>
        )}
        {manager && (
          <Card className="lg:col-span-3">
            <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">Sender address</h2>
                <p className="text-sm text-slate-600">
                  The postal address printed at the bottom of every marketing e-mail. Nothing can be sent without it.
                </p>
              </div>
              <ButtonLink href="/marketing/settings" variant="secondary">Open sender address</ButtonLink>
            </div>
          </Card>
        )}
        {canManageEmailTemplates(me) && (
          <Card className="lg:col-span-3">
            <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">E-mail templates</h2>
                <p className="text-sm text-slate-600">
                  The wording a campaign can use. The same templates are used for one-to-one e-mails.
                </p>
              </div>
              <ButtonLink href="/communications/templates" variant="secondary">Open templates</ButtonLink>
            </div>
          </Card>
        )}
        {admin && (
          <Card className="lg:col-span-3">
            <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">E-mail suppression list</h2>
                <p className="text-sm text-slate-600">
                  Addresses that never receive marketing e-mail. Check an address or lift an entry.
                </p>
              </div>
              <ButtonLink href="/marketing/suppressions" variant="secondary">Open the list</ButtonLink>
            </div>
          </Card>
        )}
      </div>
    </>
  ); // prettier-ignore
}
