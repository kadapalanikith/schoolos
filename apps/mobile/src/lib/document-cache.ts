import { Directory, Paths } from "expo-file-system";

/**
 * One private folder for documents opened from SchoolOS (answers, report cards). It is
 * emptied before every download and on sign-out, so children's records don't pile up.
 */
export const documentFolder = () => new Directory(Paths.cache, "schoolos-documents");

export function clearDocuments(): void {
  try {
    const folder = documentFolder();
    if (folder.exists) folder.delete();
  } catch {
    // The cache can also be cleared by the system; nothing depends on this.
  }
}
