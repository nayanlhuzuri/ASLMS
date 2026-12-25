"use client";

/**
 * The side panel of a Cases list row, "Case details" (design case-workspace-admin, decision 20; Work list template):
 * the row's facts and the full remark, with "Open case page" when the caller can open the case. It never sends or
 * recalls: those stay on the case page, where the card's flags are current. Court Record (design
 * data-collection-redesign, decision 51): what the court record lacks, and Update From the Court for its holders.
 */
import Link from "next/link";
import type { ReactNode } from "react";

import { CourtRecordLoader } from "@/components/case/CourtUpdate";
import { buttonClass, CaseLink, KvList, SidePanel, type CaseRefLike } from "@/components/ui";
import { T } from "@/lib/messages";
import { casePath } from "@/lib/refs";

import s from "./files.module.css";

export function FilePanel({
  caseRef,
  visible = true,
  facts,
  remark,
  onClose,
}: {
  caseRef: (CaseRefLike & { petitioner_summary?: string | null; respondent_summary?: string | null }) | null;
  visible?: boolean;
  facts: [ReactNode, ReactNode][];
  remark: string | null | undefined;
  onClose: () => void;
}) {
  return (
    <SidePanel
      open={caseRef !== null}
      title={T.files.details}
      onClose={onClose}
      footer={
        caseRef && visible ? (
          <Link href={casePath(caseRef.ref_no)} className={buttonClass("primary")} data-variant="primary">
            {T.files.openCase}
          </Link>
        ) : null
      }
    >
      {caseRef ? (
        <div className="stack">
          <KvList items={[[T.files.case, <CaseLink key="c" value={caseRef} visible={visible} />], ...facts]} />
          {/* design data-collection-redesign, decision 51: the notice and Update From the Court for holders */}
          {visible ? <CourtRecordLoader caseRef={caseRef.ref_no} /> : null}
          <section aria-label={T.files.remark}>
            <h3>{T.files.remark}</h3>
            {remark ? <div className={s.full}>{remark}</div> : <p className="muted">{T.files.noRemark}</p>}
          </section>
        </div>
      ) : null}
    </SidePanel>
  );
}
