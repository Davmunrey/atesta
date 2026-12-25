import { expect, test } from "@playwright/test";
import { everyView, signIn } from "./staff";

/** "Messages" (#718) against the real operator API: support reads what a customer wrote and answers. */
test("support answers a customer's message", async ({ page }) => {
  await signIn(page, "support@atesta.test");
  await page.getByRole("navigation", { name: "Secciones del portal" }).getByRole("link", { name: "Mensajes" }).click();
  const row = page.getByRole("region", { name: "Conversaciones" }).getByRole("row", { name: /Clínica Norte/ });
  await expect(row.getByText("Espera respuesta")).toBeVisible();
  await everyView(page, "messages");
  await row.getByRole("link").click();
  await expect(page.getByText("¿Cómo exporto el dossier?")).toBeVisible();
  await everyView(page, "a conversation");
  await page.getByLabel("Tu respuesta").fill("Desde la página del dossier, con «Exportar».");
  await page.getByRole("button", { name: "Enviar respuesta" }).click();
  await expect(page.getByText("Desde la página del dossier, con «Exportar».")).toBeVisible();
  await expect(page.getByText("Respondida")).toBeVisible();
});
