"use client";

/**
 * "Versions of This Note" (design precedent-notes-portal, decision 16): the kit `Modal` with a `DataTable` of the
 * note's versions, newest first, from the note view's own `versions` (nothing more is read): Version with "Shown" for
 * the version on the page, the state in words, when it finished, and a ghost "Read" for an ended version, which closes
 * the modal and sets `?version=`.
 */
import { Badge, Button, DataTable, Modal, type Column } from "@/components/ui";
import type { PrecedentVersionBrief } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { T } from "@/lib/messages";
import { ended, stateWords } from "@/lib/precedent";

const P = T.precedent;

export function versionColumns(shown: number, onRead: (v: PrecedentVersionBrief) => void): Column<PrecedentVersionBrief>[] {
  return [
    {
      key: "version",
      header: P.versionCols.version,
      primary: true,
      rowHeader: true,
      cell: (v) => (
        <span>
          {P.versionN(v.version)} {v.version === shown ? <Badge>{P.shownBadge}</Badge> : null}
        </span>
      ),
    },
    { key: "state", header: P.versionCols.state, cell: (v) => stateWords(v.state) },
    { key: "finished", header: P.versionCols.finished, cell: (v) => (v.finished_at ? formatDateTime(v.finished_at) : P.notYet) },
    {
      key: "read",
      header: <span className="visually-hidden">{P.versionCols.read}</span>,
      label: P.versionCols.read,
      actions: true,
      cell: (v) =>
        ended(v.state) ? (
          <Button variant="ghost" size="sm" aria-label={P.readVersion(v.version)} onClick={() => onRead(v)}>
            {P.read}
          </Button>
        ) : null,
    },
  ];
}

export function NoteVersions({
  open,
  onClose,
  versions,
  shown,
  onRead,
}: {
  open: boolean;
  onClose: () => void;
  versions: PrecedentVersionBrief[];
  shown: number;
  onRead: (version: number) => void;
}) {
  return (
    <Modal open={open} title={P.versionsTitle} onClose={onClose}>
      <DataTable
        caption={P.versionsCaption}
        rows={versions}
        rowKey={(v) => String(v.version)}
        columns={versionColumns(shown, (v) => {
          onClose();
          onRead(v.version);
        })}
      />
    </Modal>
  );
}
