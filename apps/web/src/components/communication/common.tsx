"use client";

import type { AttachmentInput, AttachmentOut, FileUpload, UploadLimits } from "@schoolos/types";
import { Button } from "@schoolos/ui";
import { Download, Trash2 } from "lucide-react";
import { fileSize } from "@/components/academics/common";
import { api } from "@/lib/api";

/** The server's limits for announcements and messages; it checks size, type and content itself. */
export const ATTACHMENT_LIMITS: UploadLimits = { max_file_mb: 5, allowed_file_types: ["pdf", "image", "document", "text"] };
export const asAttachment = (f: FileUpload): AttachmentInput => ({ file_name: f.file_name, data: f.content_base64 });

export function Attachments({ files, onRemove }: { files: AttachmentOut[]; onRemove?: (f: AttachmentOut) => void }) {
  if (files.length === 0) return null;
  return (
    <ul className="flex flex-wrap gap-2">
      {files.map((f) => (
        <li key={f.id} className="flex items-center rounded-lg border border-border bg-surface text-sm">
          <a className="flex items-center gap-2 px-3 py-2 font-medium hover:underline" href={api.announcements.fileUrl(f.id)} download>
            <Download className="size-4 shrink-0 text-muted-foreground" aria-hidden />
            <span className="max-w-52 truncate">{f.file_name}</span>
            <span className="font-normal text-muted-foreground">{fileSize(f.byte_size)}</span>
          </a>
          {onRemove ? (
            <Button size="icon" variant="ghost" aria-label={`Remove ${f.file_name}`} onClick={() => onRemove(f)}>
              <Trash2 aria-hidden />
            </Button>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
