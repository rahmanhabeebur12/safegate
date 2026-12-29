import { PaperPlaneTilt } from "@phosphor-icons/react";
import { useState } from "react";
import { post, type CallRow } from "../api";
import { ErrorNote, ForwardStatus } from "./shared";

/** Asks an admin to look at a blocked call. The call stays blocked, and it can be forwarded once. */
export function Forward({ call }: { call: CallRow }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");

  async function send() {
    setSent(true);
    setError("");
    try { await post(`/api/calls/${call.id}/forward`, { reason }); } catch (e) { setError((e as Error).message); setSent(false); }
  }

  // Clicks in here must not open or close the row.
  return (
    <div className="mt-1.5 cursor-default" onClick={(e) => e.stopPropagation()}>
      {call.forward ? (
        <>
          <ForwardStatus status={call.forward.status} />
          {call.forward.admin_reason && <span className="block break-words text-sm text-soft">{call.forward.status === "KEPT" || call.forward.status === "RELEASED" ? "Admin: " : ""}{call.forward.admin_reason}</span>}
        </>
      ) : !open ? (
        <button className="btn btn-sm" onClick={() => setOpen(true)}><PaperPlaneTilt aria-hidden />Forward to admin</button>
      ) : (
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
          {call.never_releasable && <p className="text-sm text-warn-text">An admin can review this but can never release it. {call.never_releasable}.</p>}
          <input className="input" autoFocus aria-label="Reason for the admin (optional)" placeholder="Reason (optional)" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
          <ErrorNote message={error} />
          <div className="flex gap-2">
            <button className="btn-primary btn-sm" disabled={sent}>Send to admin</button>
            <button type="button" className="btn btn-sm" disabled={sent} onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </form>
      )}
    </div>
  );
}
