import type { Metadata } from "next";
import Link from "next/link";

import { Pagination } from "@/components/pagination";
import { AddressCheck, LiftSuppression } from "@/components/suppression-views";
import {
  Card,
  EmptyState,
  ErrorAlert,
  Forbidden,
  PageHeader,
  SuccessAlert,
  cx,
} from "@/components/ui";
import { ApiError, toErrorInfo } from "@/lib/api-error";
import { formatDate } from "@/lib/format";
import { canArchiveMarketing } from "@/lib/permissions";
import { apiFetch, getMe } from "@/lib/server/api";
import {
  initialCheckState,
  suppressionReason,
  suppressionSource,
  type SuppressionPage,
} from "@/lib/unsubscribe";

import { checkAddress, liftSuppression } from "./actions";

export const metadata: Metadata = { title: "E-mail suppression list" };

const PAGE_SIZE = 25;

export default async function SuppressionsPage({
  searchParams,
}: PageProps<"/marketing/suppressions">) {
  const raw = await searchParams;
  const one = (v: string | string[] | undefined) =>
    (Array.isArray(v) ? v[0] : v) ?? "";
  const me = await getMe();
  // Administrators only: the list is where an entry is lifted. The API refuses everyone else too.
  if (!canArchiveMarketing(me)) return <Forbidden />;
  const history = one(raw.state) === "lifted";
  const pageNumber = Math.min(
    Math.max(Number.parseInt(one(raw.page), 10) || 1, 1),
    5000,
  );
  const query = new URLSearchParams({
    state: history ? "lifted" : "active",
    limit: String(PAGE_SIZE),
    offset: String((pageNumber - 1) * PAGE_SIZE),
  });

  let data: SuppressionPage;
  try {
    data = await apiFetch<SuppressionPage>(`/marketing/suppressions?${query}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return <Forbidden />;
    return (
      <ErrorAlert
        title="The suppression list could not be loaded"
        error={toErrorInfo(error)}
      />
    );
  }
  const href = (page: number) => {
    const p = new URLSearchParams();
    if (history) p.set("state", "lifted");
    if (page > 1) p.set("page", String(page));
    return p.toString()
      ? `/marketing/suppressions?${p}`
      : "/marketing/suppressions";
  };
  const tab = (isHistory: boolean, label: string) => (
    <Link
      href={
        isHistory
          ? "/marketing/suppressions?state=lifted"
          : "/marketing/suppressions"
      }
      aria-current={history === isHistory ? "page" : undefined}
      className={cx(
        "rounded-md px-3 py-1.5 text-sm font-medium",
        history === isHistory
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
        title="E-mail suppression list"
        description="Addresses that never receive marketing e-mail: people who unsubscribed, addresses that bounced or marked a message as spam. Only a fingerprint of each address is kept, so the list shows no addresses."
      />
      {one(raw.done) === "lifted" && (
        <div className="mb-4">
          <SuccessAlert>The suppression was lifted.</SuccessAlert>
        </div>
      )}
      <Card className="mb-6">
        <div className="px-5 py-4">
          <h2 className="mb-3 text-base font-semibold text-slate-900">Is an address on the list?</h2>
          <AddressCheck
            check={checkAddress}
            initial={initialCheckState}
            lift={liftSuppression}
          />
        </div>
      </Card>
      <div className="mb-4 flex gap-2" role="group" aria-label="Show">
        {tab(false, "On the list")}
        {tab(true, "Lifted (history)")}
      </div>
      <Card>
        {data.items.length === 0 ? (
          <EmptyState
            title={history ? "Nothing has been lifted" : "The list is empty"}
            description={history ? undefined : "People who click the unsubscribe link in a marketing e-mail appear here."}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <caption className="sr-only">{history ? "Lifted suppressions" : "Suppressed addresses"}, page {pageNumber}</caption>
              <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-600">
                <tr>
                  <th scope="col" className="px-5 py-3">Reason</th>
                  <th scope="col" className="hidden px-5 py-3 md:table-cell">Added by</th>
                  <th scope="col" className="px-5 py-3">Added</th>
                  <th scope="col" className="hidden px-5 py-3 lg:table-cell">Fingerprint</th>
                  <th scope="col" className="px-5 py-3">{history ? "Lifted" : <span className="sr-only">Actions</span>}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((s) => (
                  <tr key={s.id}>
                    <td className="px-5 py-3 font-medium text-slate-900">{suppressionReason(s.reason)}</td>
                    <td className="hidden px-5 py-3 text-slate-700 md:table-cell">{suppressionSource(s.source)}</td>
                    <td className="px-5 py-3 text-slate-700">{formatDate(s.created_at)}</td>
                    <td className="hidden px-5 py-3 font-mono text-xs text-slate-600 lg:table-cell">{s.hash_prefix}</td>
                    <td className="px-5 py-3 text-slate-700">
                      {history ? (
                        <>
                          {s.lifted_at && formatDate(s.lifted_at)}
                          {s.lift_note && <p className="max-w-xs text-xs text-slate-600">{s.lift_note}</p>}
                        </>
                      ) : (
                        <LiftSuppression id={s.id} lift={liftSuppression.bind(null, s.id)} />
                      )}
                    </td>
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
