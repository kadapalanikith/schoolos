import type { FileGroup, FileUpload, UploadLimits } from "@schoolos/types";
import * as DocumentPicker from "expo-document-picker";
import { File } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { getAccessToken } from "./auth/tokens";
import { clearDocuments, documentFolder } from "./document-cache";

const MIME: Record<FileGroup, string[]> = {
  pdf: ["application/pdf"],
  image: ["image/jpeg", "image/png", "image/webp"],
  document: [
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  ],
  text: ["text/plain"],
};
const WORDS: Record<FileGroup, string> = { pdf: "PDF", image: "photo", document: "Word, PowerPoint or Excel", text: "plain text" };

export const limitsText = (l: UploadLimits) => `${l.allowed_file_types.map((t) => WORDS[t]).join(", ")}. Up to ${l.max_file_mb} MB.`;

/** Lets the person choose one file. Null when they change their mind. The server checks the content again. */
export async function pickFile(limits: UploadLimits): Promise<FileUpload | null> {
  const picked = await DocumentPicker.getDocumentAsync({
    type: limits.allowed_file_types.flatMap((t) => MIME[t]),
    copyToCacheDirectory: true,
    base64: false,
  });
  const asset = picked.canceled ? undefined : picked.assets[0];
  if (!asset) return null;
  const copy = new File(asset.uri);
  try {
    if ((asset.size ?? copy.size) > limits.max_file_mb * 1024 * 1024) {
      throw new Error(`“${asset.name}” is larger than ${limits.max_file_mb} MB. Choose a smaller file.`);
    }
    return { file_name: asset.name, content_base64: await copy.base64() };
  } finally {
    if (copy.exists) copy.delete();
  }
}

/**
 * Downloads a protected document with the person's own token, then hands it to the phone's
 * share sheet to open, save or print. The address alone gives no access.
 */
export async function openDocument(url: string, fileName: string, mimeType: string): Promise<void> {
  if (!(await Sharing.isAvailableAsync())) throw new Error("This device can't open documents from SchoolOS.");
  const token = await getAccessToken();
  if (!token) throw new Error("Please sign in again.");
  clearDocuments();
  const folder = documentFolder();
  folder.create({ intermediates: true, idempotent: true });
  const safe = fileName.replace(/[^\p{L}\p{M}\p{N}._ -]/gu, "_").slice(-100) || "document";
  let file: File;
  try {
    file = await File.downloadFileAsync(url, new File(folder, safe), { headers: { Authorization: `Bearer ${token}` } });
  } catch {
    throw new Error("The document couldn't be downloaded. Check your connection and try again.");
  }
  await Sharing.shareAsync(file.uri, { mimeType, dialogTitle: fileName });
}
