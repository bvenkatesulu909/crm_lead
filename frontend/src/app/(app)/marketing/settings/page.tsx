import type { Metadata } from "next";
import Link from "next/link";

import { MarketingSettingsForm } from "@/components/marketing-settings-form";
import {
  Card,
  ErrorAlert,
  Forbidden,
  PageHeader,
  SuccessAlert,
} from "@/components/ui";
import { ApiError, toErrorInfo } from "@/lib/api-error";
import { initialFormState } from "@/lib/form-state";
import type { MarketingSettings } from "@/lib/marketing";
import {
  canManageMarketingSettings,
  canWriteMarketing,
} from "@/lib/permissions";
import { apiFetch, getMe } from "@/lib/server/api";

import { saveSettings } from "./actions";

export const metadata: Metadata = { title: "Sender address" };

export default async function MarketingSettingsPage({
  searchParams,
}: PageProps<"/marketing/settings">) {
  const raw = await searchParams;
  const saved = raw.done === "saved";
  const me = await getMe();
  // Managers read it; only administrators change it. The API decides both again.
  if (!canWriteMarketing(me)) return <Forbidden />;
  let settings: MarketingSettings;
  try {
    settings = await apiFetch<MarketingSettings>("/marketing/settings");
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return <Forbidden />;
    return (
      <ErrorAlert
        title="The settings could not be loaded"
        error={toErrorInfo(error)}
      />
    );
  }
  const admin = canManageMarketingSettings(me);
  return (
    <>
      <PageHeader
        title="Sender address"
        description="The postal address printed at the bottom of every marketing e-mail, next to the unsubscribe link."
        actions={<Link href="/marketing" className="text-sm font-medium text-brand-700 hover:underline">Back to Marketing</Link>}
      />
      {saved && <SuccessAlert>The address was saved.</SuccessAlert>}
      <Card className="max-w-2xl">
        {admin ? (
          <MarketingSettingsForm
            action={saveSettings.bind(null, settings.version)}
            initialState={initialFormState}
            address={settings.postal_address}
          />
        ) : (
          <div className="space-y-2 px-5 py-4 text-sm text-slate-700">
            {settings.postal_address === null ? (
              <p>No address is saved yet. Ask an administrator to add one: nothing can be sent without it.</p>
            ) : (
              <p className="whitespace-pre-line">{settings.postal_address}</p>
            )}
            <p className="text-slate-500">Only administrators change it.</p>
          </div>
        )}
      </Card>
    </>
  ); // prettier-ignore
}
