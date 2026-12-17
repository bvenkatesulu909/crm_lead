import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { CampaignResultsCard } from "@/components/campaign-results-card";
import {
  messageRows,
  type Campaign,
  type CampaignFigures,
} from "@/lib/marketing";

function campaign(status: Campaign["status"]): Campaign {
  return {
    id: "c1",
    name: "Diwali offer",
    description: null,
    channel: "email",
    status,
    start_date: null,
    end_date: null,
    created_by: "u1",
    archived_at: null,
    segment_id: null,
    segment_name: null,
    segment_archived: false,
    template_id: null,
    template_name: null,
    template_inactive: false,
    version: 1,
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-01T09:00:00Z",
  };
}

function figures(changes: Partial<CampaignFigures> = {}): CampaignFigures {
  return {
    members: { total: 4, by_status: {}, skip_reasons: {} },
    messages: {},
    sending_available: true,
    sending_note: null,
    ...changes,
  };
}

describe("messageRows", () => {
  it("lists only statuses with people, in a readable order, in plain words", () => {
    const rows = messageRows({ failed: 1, sent: 3, queued: 0, delivered: 0 });
    expect(rows.map((r) => r.label)).toEqual(["Sent", "Not sent (failed)"]);
    expect(rows.map((r) => r.count)).toEqual([3, 1]);
  });

  it("copes with no figures at all", () => {
    expect(messageRows(undefined)).toEqual([]);
  });
});

describe("CampaignResultsCard", () => {
  it("shows nothing when the figures could not be loaded", () => {
    const { container } = render(
      <CampaignResultsCard campaign={campaign("active")} figures={null} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("copes with figures that carry no member numbers", () => {
    render(
      <CampaignResultsCard
        campaign={campaign("active")}
        figures={{ messages: { sent: 2 } } as unknown as CampaignFigures}
      />,
    );
    expect(screen.getByText("Sent")).toBeInTheDocument();
  });

  it("says nothing was made yet", () => {
    render(
      <CampaignResultsCard
        campaign={campaign("scheduled")}
        figures={figures()}
      />,
    );
    expect(
      screen.getByText("No message has been made for this campaign yet."),
    ).toBeInTheDocument();
  });

  it("counts the messages and names why people got none", () => {
    render(
      <CampaignResultsCard
        campaign={campaign("active")}
        figures={figures({
          messages: { queued: 2, sent: 5 },
          members: {
            total: 9,
            by_status: {},
            skip_reasons: {
              consent_unknown: 1,
              consent_withdrawn: 1,
              no_email: 0,
            },
          },
        })}
      />,
    );
    expect(screen.getByText("Waiting to be sent")).toBeInTheDocument();
    expect(screen.getByText("5")).toBeInTheDocument();
    expect(screen.getByText("No consent on record: 1")).toBeInTheDocument();
    expect(screen.getByText("Said no or unsubscribed: 1")).toBeInTheDocument();
    expect(screen.queryByText(/No e-mail address/)).not.toBeInTheDocument();
    expect(
      screen.getByText(/mailed to the test inbox on this computer only/),
    ).toBeInTheDocument();
  });

  it("warns that starting does not e-mail anyone when this server does not send", () => {
    render(
      <CampaignResultsCard
        campaign={campaign("scheduled")}
        figures={figures({
          sending_available: false,
          sending_note: "Sending campaigns is switched off on this server.",
        })}
      />,
    );
    const note = screen.getByRole("note");
    expect(note).toHaveTextContent("switched off on this server");
    expect(note).toHaveTextContent("does not e-mail anyone here");
  });

  it("does not warn about a finished campaign, and shows words as plain text", () => {
    render(
      <CampaignResultsCard
        campaign={campaign("completed")}
        figures={figures({
          sending_available: false,
          sending_note: "<script>alert(1)</script>",
          messages: { sent: 1 },
        })}
      />,
    );
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
  });
});
