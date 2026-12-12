"use client";

/**
 * Enter From a Sheet (`/case-entries/imports`; design manual-case-entry, round 6, decisions 49 and 55): Download
 * Template, Check a Sheet as the page's one primary (a dialog with the file and, for an officer of several departments,
 * the department), and the sheets already checked, newest first. Checking calls no court system; the sheet is scanned
 * and never stored. Display only: the API decides who may check, read or apply a sheet (`cases.enter_bulk`, with
 * `cases.enter` for the writes).
 */
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { DepartmentChoice, useOfficeRequired } from "@/components/inbox/dialogs";
import {
  Badge,
  Button,
  buttonClass,
  ConfirmDialog,
  DataTable,
  EmptyState,
  ErrorBanner,
  FileField,
  isUpdating,
  Loading,
  Notice,
  OfficeName,
  PageHeader,
  Pagination,
  Updating,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import { CASE_IMPORTS_KEY, useCaseImports, useMe } from "@/lib/api/hooks";
import type { CaseImport } from "@/lib/api/types";
import { can } from "@/lib/can";
import {
  bulkDepartments,
  importPath,
  SHEET_ACCEPT,
  SHEET_MAX_BYTES,
  SHEET_MAX_ROWS,
  sheetProblem,
  statusTone,
  TEMPLATE_URL,
} from "@/lib/caseImport";
import { labelFor } from "@/lib/displayLabels";
import { setFlash } from "@/lib/flash";
import { formatBytes, formatDateTime } from "@/lib/format";
import { CASE_IMPORT_ERRORS, T } from "@/lib/messages";
import { useAction } from "@/lib/useAction";

const C = T.caseImport;
// useCaseImport and useCaseImports keep the earlier rows (keepPreviousData) while a filter or page loads
export const LIST_PAGE = 25;

/** The dialog's error texts: a sheet ASLMS could not read says why, in the server's words. */
export function importErrors(error: unknown) {
  const why = error instanceof ApiError && error.code === "bad_file" ? error.message : null;
  return why ? { ...CASE_IMPORT_ERRORS, bad_file: () => C.badFile(why.replace(/\.$/, "")) } : CASE_IMPORT_ERRORS;
}

export function CheckSheetDialog({ open, departments, onClose }: { open: boolean; departments: string[]; onClose: () => void }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const choice = useOfficeRequired(departments);
  const [file, setFile] = useState<File | null>(null);
  const [tried, setTried] = useState(false);
  const check = useAction();
  const problem = sheetProblem(file);

  function close() {
    setFile(null);
    setTried(false);
    check.reset();
    onClose();
  }

  async function send() {
    setTried(true);
    if (problem || !choice.check()) return;
    const form = new FormData();
    form.append("file", file!, file!.name);
    if (choice.office) form.append("office_code", choice.office);
    let caught: unknown = null;
    const out = await check.run(async () => {
      try {
        return await api<CaseImport>("/case-entries/imports", { method: "POST", body: form });
      } catch (error) {
        caught = error;
        throw error;
      }
    });
    if (out.ok) {
      await queryClient.invalidateQueries({ queryKey: CASE_IMPORTS_KEY });
      setFlash(C.checkedToast(out.value.row_count));
      router.push(importPath(out.value.id));
      return;
    }
    choice.onError(caught);
  }

  return (
    <ConfirmDialog
      open={open}
      title={C.checkTitle}
      onClose={close}
      onConfirm={() => void send()}
      busy={check.busy}
      error={check.error}
      messages={importErrors(check.error)}
      confirmLabel={C.checkConfirm}
      confirmDisabled={check.busy}
    >
      <DepartmentChoice choice={choice} />
      <FileField
        label={C.fileField}
        hint={C.fileHint(formatBytes(SHEET_MAX_BYTES), SHEET_MAX_ROWS)}
        accept={SHEET_ACCEPT}
        required
        error={tried ? (problem ?? undefined) : undefined}
        onFiles={(files) => setFile(files[0] ?? null)}
      />
      <p className="muted">{C.rulesNotice}</p>
    </ConfirmDialog>
  );
}

export function Imports({ page = 1 }: { page?: number }) {
  const me = useMe();
  const router = useRouter();
  const [checking, setChecking] = useState(false);
  const sight = can(me.data, "cases.enter_bulk");
  const departments = bulkDepartments(me.data);
  const offset = (page - 1) * LIST_PAGE;
  const list = useCaseImports(offset, LIST_PAGE, sight);

  if (me.isPending) return <Loading />;
  if (!sight) {
    return (
      <div className="stack">
        <PageHeader title={C.title} />
        <EmptyState>{C.noDepartmentText}</EmptyState>
      </div>
    );
  }
  const enters = departments.length > 0;
  return (
    <div className="stack">
      <PageHeader
        title={C.title}
        subtitle={C.subtitle}
        actions={
          <a href={TEMPLATE_URL} className={buttonClass("secondary")} download>
            {C.templateButton}
          </a>
        }
        primary={enters ? <Button onClick={() => setChecking(true)}>{C.checkButton}</Button> : undefined}
      />
      <Notice>{C.rulesNotice}</Notice>
      {list.isPending ? <Loading /> : null}
      <ErrorBanner error={list.error} onRetry={() => list.refetch()} />
      {list.data ? (
        <Updating active={isUpdating(list)} className="stack">
          <h2>{C.pastTitle}</h2>
          <DataTable
            caption={C.pastCaption}
            rows={list.data.items}
            rowKey={(r) => r.id}
            rowLabel={(r) => r.file_name}
            onRowClick={(r) => router.push(importPath(r.id))}
            empty={<EmptyState title={C.emptyTitle}>{C.emptyText}</EmptyState>}
            columns={[
              { key: "file", header: C.fileCol, primary: true, cell: (r) => r.file_name },
              {
                key: "department",
                header: C.departmentCol,
                cell: (r) => <OfficeName code={r.department?.code} name={r.department?.name} />,
              },
              {
                key: "status",
                header: C.statusCol,
                cell: (r) => <Badge tone={statusTone(r.status)}>{labelFor(C.statuses, r.status)}</Badge>,
              },
              { key: "rows", header: C.rowsCol, cell: (r) => C.rowsCount(r.row_count) },
              { key: "checked", header: C.checkedCol, cell: (r) => C.checkedBy(r.checked_by, formatDateTime(r.created_at)) },
            ]}
          />
          <Pagination
            offset={offset}
            limit={LIST_PAGE}
            total={list.data.total}
            onChange={(next) => router.replace(`/case-entries/imports${next > 0 ? `?page=${Math.floor(next / LIST_PAGE) + 1}` : ""}`)}
          />
        </Updating>
      ) : null}
      {enters ? <CheckSheetDialog open={checking} departments={departments} onClose={() => setChecking(false)} /> : null}
    </div>
  );
}
