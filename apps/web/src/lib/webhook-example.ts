/** The check a receiver makes, shown in the API reference. `test_webhook_send.py` runs this exact
 *  text against a real notice, so the documentation cannot drift from what Grulla signs. */
export const VERIFY_EXAMPLE = `import base64, hashlib, hmac, time

def is_from_grulla(secret, headers, body):
    """body: the bytes received, before reading the JSON."""
    sent_at = headers["webhook-timestamp"]
    if abs(time.time() - int(sent_at)) > 300:
        return False
    key = base64.b64decode(secret.removeprefix("whsec_"))
    signed = f"{headers['webhook-id']}.{sent_at}.".encode() + body
    digest = hmac.new(key, signed, hashlib.sha256).digest()
    expected = "v1," + base64.b64encode(digest).decode()
    received = headers["webhook-signature"].split(" ")
    return any(hmac.compare_digest(expected, one) for one in received)`;

export const NOTICE_EXAMPLE = `{
  "type": "incident.created",
  "timestamp": "2026-12-24T09:30:00Z",
  "data": {
    "object": "incident",
    "id": "7f0c1c52-5a0e-4c0e-9a51-1f2f1f0f7a10",
    "organization_id": "0b9d6a7e-2f3c-4a57-8d5c-3c1c5f6f2f11",
    "url": "https://…/app/incident?org=0b9d6a7e-…&id=7f0c1c52-…"
  }
}`;

/** The two fields of the issue Jira creates, in Jira's own notation. */
export const JIRA_EXAMPLE = `Summary: Grulla: {{webhookData.type}}
Description: {{webhookData.data.url}}`;
