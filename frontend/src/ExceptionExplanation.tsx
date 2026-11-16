import { Link } from "react-router-dom";
import { AlertTriangle } from "lucide-react";
import { label } from "./api";
import type { Check } from "./types";
export default function ExceptionExplanation({ check }: { check: Check }) {
  const original =
    typeof check.evidence?.invoice_id === "string"
      ? check.evidence.invoice_id
      : null;
  return (
    <article className={"exception-card " + (check.blocking ? "blocking" : "")}>
      <div className="exception-title">
        <AlertTriangle size={18} />
        <h3>{check.title || label(check.code)}</h3>
        <small>{check.blocking ? "Blocks approval" : "Review required"}</small>
      </div>
      <p>{check.what_went_wrong || check.explanation}</p>
      <div className="exception-values">
        <div>
          <small>EXPECTED</small>
          <strong>
            {check.expected_display ??
              JSON.stringify(check.expected ?? "Not available")}
          </strong>
        </div>
        <div>
          <small>ACTUAL</small>
          <strong>
            {check.actual_display ??
              JSON.stringify(check.actual ?? "Not available")}
          </strong>
        </div>
      </div>
      <p className="why">
        <strong>Why it matters</strong>{" "}
        {check.why_it_matters ||
          "This control protects financial accuracy and authorization."}
      </p>
      <div className="next-action">
        <strong>Next action</strong>
        <p>
          {check.recommended_action ||
            "Compare the source and authorization, correct supported errors and revalidate."}
        </p>
      </div>
      {original && (
        <Link className="text-link" to={"/invoices/" + original}>
          Open original invoice
        </Link>
      )}
      <details>
        <summary>Supporting evidence and rule code</summary>
        <pre>
          {JSON.stringify({ code: check.code, ...check.evidence }, null, 2)}
        </pre>
      </details>
    </article>
  );
}
