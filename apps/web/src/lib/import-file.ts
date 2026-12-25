import { ApiError } from "@atesta/ui/api-error";
import { MAX_IMPORT_BYTES } from "@/lib/api/imports";

/** What is wrong with a spreadsheet, said before the file is sent; the API checks it again. */
export function refusedSheet(file: File): ApiError | null {
  if (!/\.(xlsx|csv)$/i.test(file.name)) return new ApiError(415, "import.file_type");
  if (file.size === 0) return new ApiError(422, "import.file_empty");
  return file.size > MAX_IMPORT_BYTES ? new ApiError(413, "import.file_too_large") : null;
}
