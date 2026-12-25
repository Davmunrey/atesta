import contract from "../../../operator/contract/messages/en.json";
import messages from "../../messages/en.json";

/**
 * The portal's texts: its own messages plus the `operator.*` error texts the operator API's
 * contract keeps complete (`apps/operator/contract/messages`), never copied.
 */
export const MESSAGES = { ...messages, errors: { ...messages.errors, ...contract.errors } } as const;
