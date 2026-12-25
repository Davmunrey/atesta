/** A file and what the person chose about it, as every route that reads one takes them. The API keeps no
 *  copy: the file travels again with each step. */
export function multipart(file: File, options: object) {
  return {
    body: { file: file as unknown as string },
    bodySerializer: () => {
      const form = new FormData();
      form.set("options", JSON.stringify(options));
      form.set("file", file, file.name);
      return form;
    },
  };
}
