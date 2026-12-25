import { expect, test } from "@playwright/test";
import { everyView, signIn } from "./staff";

/** "Service status" (#721) against the real operator API: support opens an incident and solves it. */
test("support publishes an incident, then solves it", async ({ page }) => {
  await signIn(page, "support@atesta.test");
  await page.getByRole("navigation", { name: "Secciones del portal" }).getByRole("link", { name: "Estado del servicio" }).click();
  const form = page.getByRole("region", { name: "Abrir una incidencia" });
  await form.getByLabel("Qué parte falla").selectOption({ label: "Correos y avisos" });
  await form.getByLabel("Texto en español").fill("Los correos salen con retraso.");
  await form.getByLabel("Texto en inglés").fill("Emails are late.");
  await everyView(page, "service status");
  await form.getByRole("button", { name: "Publicar la incidencia" }).click();
  const incident = page.getByRole("region", { name: "Correos y avisos" });
  await expect(incident.getByText("Emails are late.")).toBeVisible();
  await everyView(page, "an open incident");
  await incident.getByLabel("En qué punto está").selectOption({ label: "Resuelta" });
  await incident.getByLabel("Texto en español").fill("Ya salen a su hora.");
  await incident.getByLabel("Texto en inglés").fill("They are on time again.");
  await incident.getByRole("button", { name: "Publicar la actualización" }).click();
  await expect(page.getByRole("region", { name: "Resueltas en los últimos 30 días" }).getByText("Ya salen a su hora.")).toBeVisible();
  await expect(incident).toHaveCount(0);
});
