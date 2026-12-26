import { File as NodeFile } from "node:buffer";

// Since Node 24, a request takes only Node's own `File`: with jsdom's, a file goes out empty and
// reading the form back fails. So Node's stands in while a request is built or its form is read.
if (typeof window !== "undefined") {
  const jsdomFile = globalThis.File;
  let using = 0;
  const swap = () => { using += 1; globalThis.File = NodeFile as unknown as typeof File; };
  const restore = () => { using -= 1; if (using === 0) globalThis.File = jsdomFile; };

  const Plain = globalThis.Request;
  globalThis.Request = class extends Plain {
    constructor(...args: ConstructorParameters<typeof Request>) {
      swap();
      try { super(...args); } finally { restore(); }
    }
  };
  // On the method's owner: `clone()` answers with Node's own class.
  let owner = Plain.prototype;
  while (!Object.hasOwn(owner, "formData")) owner = Object.getPrototypeOf(owner) as Request;
  const read = owner.formData;
  owner.formData = async function (this: Request) {
    swap();
    try { return await read.call(this); } finally { restore(); }
  };
}
