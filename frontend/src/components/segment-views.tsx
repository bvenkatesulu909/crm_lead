import { leftOut, plural, type AudienceCounts } from "@/lib/segments";

/**
 * Who a segment reaches, in numbers only (no names or addresses ever reach the browser). The big
 * number is the people who have an e-mail address AND said yes to e-mail; the rest are listed with
 * the reason they are left out. Counted over the contacts the signed-in person may read.
 */
export function AudienceSummary({
  counts,
  title = "Who this reaches",
}: {
  counts: AudienceCounts;
  title?: string;
}) {
  const left = leftOut(counts);
  return (
    <section aria-label={title} className="space-y-3 text-sm">
      <h2 className="text-base font-semibold text-slate-900">{title}</h2>
      <p>
        <span
          className="text-3xl font-semibold text-slate-900"
          data-testid="reachable"
        >
          {counts.reachable}
        </span>{" "}
        <span className="text-slate-700">
          {counts.reachable === 1 ? "contact can" : "contacts can"} be written
          to
        </span>
      </p>
      <p className="text-slate-700">
        {plural(counts.matching, "contact matches", "contacts match")} the
        conditions.
      </p>
      {left.length > 0 && (
        <div>
          <p className="font-medium text-slate-800">Left out:</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-slate-700">
            {left.map((row) => (
              <li key={row.key}>
                {row.count}{" "}
                {row.count === 1
                  ? row.text.replace(/^have /, "has ").replace(/^are /, "is ")
                  : row.text}
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-xs text-slate-600">
        Only contacts you are allowed to see are counted. Nothing is sent in
        this version.
      </p>
    </section>
  );
}
