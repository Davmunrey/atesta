# Runbook: publish the state of the service

- **When:** a part of Atesta fails or is slow for customers, or a planned stop is about to start.
- **Spec:** `docs/specs/customer-experience.md` (#721), `docs/specs/operator-portal.md` (screen 13).
- **Who:** an operator portal admin or support member.

## Publish

1. **Open it:** *Estado del servicio → Abrir una incidencia*. Choose the part and whether it has problems or does not work.
2. **Write both texts.** Say what a customer notices, what still works, and when the next update comes. It is public at once and
   nothing published can be edited or deleted: a mistake is corrected with another update.
3. **Never name a customer**, a person, an internal address or how an attack works. For a security incident follow
   `security-incident.md` first.
4. **Check** `/estado` in a window without a session. Everyone inside the application sees a notice with the link.

## While it lasts

Add an update when something changes, and at the time you promised even if nothing did. *Resuelta* closes it: the notice goes away and
the incident stays on the page for 30 days. If it comes back, open another one.

## Limits

- The page is what the team writes, not a monitor, and it is served by the same installation. If all of Atesta is down, the page
  says that it could not read the state, or does not load.
- The application asks again after 5 minutes at the soonest, when a page is opened.
