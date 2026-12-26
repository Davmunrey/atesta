"""Public interface of the notifications module (ADR-008 amendment 1, notifications spec)."""

import os

from fastapi import FastAPI

from atesta_api.modules.notifications.chat import (
    ChatRequest,
    ChatWork,
    assignment_windows,
    compose_request,
    configure_chat,
    defer_assigned,
    due_for,
    open_delivery,
    owed_notices,
    queue_assigned_chat,
    queue_clock_chat,
    queue_due_chat,
    queue_weekly_chat,
    read_clock_key,
    send_chat,
)
from atesta_api.modules.notifications.chat import finish_delivery as finish_chat
from atesta_api.modules.notifications.chat_config import ChatConfig, chat_config_from_env
from atesta_api.modules.notifications.chat_desk import (
    ChatDesk,
    DeskError,
    DeskFramework,
    DeskMeasure,
    set_chat_desk,
)
from atesta_api.modules.notifications.chat_http import ChatOutcome
from atesta_api.modules.notifications.chat_inbound import router as chat_inbound_router
from atesta_api.modules.notifications.chat_links import forget_person
from atesta_api.modules.notifications.chat_routes import link_router as chat_link_router
from atesta_api.modules.notifications.chat_routes import router as chat_router
from atesta_api.modules.notifications.chat_text import (
    AssignedMeasure,
    ChatNotice,
    assigned_notice,
    clock_notice,
    due_notice,
    sample_notice,
    weekly_notice,
)
from atesta_api.modules.notifications.clocks import (
    ClockTiming,
    IncidentClocks,
    due_milestones,
    notices_due,
    schedule_clock_notices,
    send_clock_notices,
)
from atesta_api.modules.notifications.closure import (
    email_closure,
    remind_closure,
    send_certificate,
)
from atesta_api.modules.notifications.config import (
    MailConfig,
    configure_mail,
    mail_config,
    mail_config_from_env,
)
from atesta_api.modules.notifications.deliveries import claim_delivery
from atesta_api.modules.notifications.digest import (
    DAILY_TASK,
    RETRY_TASK,
    DueItem,
    WeeklyFacts,
    defer_daily,
    is_retry_slot,
    is_send_slot,
    next_daily_run,
    notice_days,
    reported_month,
    retry_daily_mail,
    send_due_digest,
    send_weekly_summary,
    week_key,
)
from atesta_api.modules.notifications.events import NOTIFIABLE, handle_event, queue_event
from atesta_api.modules.notifications.invitations import INVITATION_TASK, send_invitation
from atesta_api.modules.notifications.kinds import CRITICAL, OPTIONAL, Kind, receivable
from atesta_api.modules.notifications.law import LawNotice, send_law_notices
from atesta_api.modules.notifications.mail import (
    FileMailer,
    Mailer,
    MailSendError,
    MemoryMailer,
    Message,
    SesMailer,
    UnsubscribeLinks,
    compose,
)
from atesta_api.modules.notifications.monthly import (
    FrameworkMonth,
    MonthlyFacts,
    is_report_day,
    send_monthly_report,
)
from atesta_api.modules.notifications.routes import public_router, router
from atesta_api.modules.notifications.service import (
    SUPPORT_ADDRESS,
    PendingNotice,
    ServiceNoticeKind,
    pending_service_notices,
    queue_service_notice,
    send_service_notice,
)
from atesta_api.modules.notifications.service_status import (
    MAX_BODY as STATUS_MAX_BODY,
)
from atesta_api.modules.notifications.service_status import Part as ServicePart
from atesta_api.modules.notifications.service_status import Severity as ServiceSeverity
from atesta_api.modules.notifications.service_status import (
    StatusOut,
    open_service_incident,
    service_status,
    update_service_incident,
)
from atesta_api.modules.notifications.service_status import UpdateState as ServiceUpdateState
from atesta_api.modules.notifications.service_status import router as status_router
from atesta_api.modules.notifications.support import (
    MAX_BODY as SUPPORT_MAX_BODY,
)
from atesta_api.modules.notifications.support import (
    SUPPORT_TASK,
    SupportConversation,
    answer_support,
    email_support_team,
    support_conversation,
    support_inbox,
)
from atesta_api.modules.notifications.support import router as support_router
from atesta_api.modules.notifications.tokens import (
    SealedLinks,
    TokenError,
    Unsubscribe,
    UnsubscribeTokens,
)
from atesta_api.modules.notifications.training import TrainingMail, send_training
from atesta_api.modules.notifications.trial import remind_trial
from atesta_api.modules.notifications.webhook_routes import router as webhook_router
from atesta_api.modules.notifications.webhook_send import (
    WebhookKeys,
    WebhookOutcome,
    WebhookRequest,
    send_webhook,
)
from atesta_api.modules.notifications.webhooks import (
    EVENT_TYPES,
    configure_webhooks,
    finish_delivery,
    take_delivery,
)


def install_notifications(app: FastAPI) -> None:
    """Routes, and the unsubscribe key when ATESTA_NOTIFICATIONS_KEY is set (else links 503)."""
    app.state.notification_tokens = UnsubscribeTokens.from_env()
    app.state.sealed_links = SealedLinks.from_env()  # employee-training spec; without it links 503
    app.include_router(router)
    app.include_router(public_router)
    app.include_router(chat_router)
    app.include_router(support_router)
    app.include_router(status_router)
    app.include_router(chat_link_router)
    app.include_router(chat_inbound_router)
    # Without ATESTA_WEBHOOK_KEY webhooks are off.
    configure_webhooks(WebhookKeys.from_env(), os.environ.get("ATESTA_WEB_BASE_URL", ""))
    app.include_router(webhook_router)


__all__ = [
    "SealedLinks",
    "TrainingMail",
    "send_training",
    "STATUS_MAX_BODY",
    "ServicePart",
    "ServiceSeverity",
    "ServiceUpdateState",
    "StatusOut",
    "open_service_incident",
    "service_status",
    "update_service_incident",
    "remind_trial",
    "email_closure",
    "remind_closure",
    "send_certificate",
    "SUPPORT_MAX_BODY",
    "SUPPORT_TASK",
    "SupportConversation",
    "answer_support",
    "email_support_team",
    "forget_person",
    "support_conversation",
    "support_inbox",
    "INVITATION_TASK",
    "send_invitation",
    "AssignedMeasure",
    "ChatConfig",
    "ChatDesk",
    "DeskError",
    "DeskFramework",
    "DeskMeasure",
    "set_chat_desk",
    "queue_weekly_chat",
    "weekly_notice",
    "week_key",
    "ChatNotice",
    "ChatOutcome",
    "ChatRequest",
    "ChatWork",
    "assigned_notice",
    "assignment_windows",
    "defer_assigned",
    "chat_config_from_env",
    "clock_notice",
    "compose_request",
    "configure_chat",
    "due_for",
    "due_notice",
    "finish_chat",
    "open_delivery",
    "notices_due",
    "owed_notices",
    "read_clock_key",
    "queue_assigned_chat",
    "queue_clock_chat",
    "queue_due_chat",
    "send_chat",
    "sample_notice",
    "EVENT_TYPES",
    "WebhookKeys",
    "WebhookOutcome",
    "WebhookRequest",
    "configure_webhooks",
    "finish_delivery",
    "send_webhook",
    "take_delivery",
    "SUPPORT_ADDRESS",
    "PendingNotice",
    "ServiceNoticeKind",
    "pending_service_notices",
    "queue_service_notice",
    "send_service_notice",
    "CRITICAL",
    "DAILY_TASK",
    "RETRY_TASK",
    "is_retry_slot",
    "retry_daily_mail",
    "DueItem",
    "WeeklyFacts",
    "FrameworkMonth",
    "MonthlyFacts",
    "is_report_day",
    "reported_month",
    "send_monthly_report",
    "NOTIFIABLE",
    "ClockTiming",
    "IncidentClocks",
    "MailConfig",
    "OPTIONAL",
    "FileMailer",
    "Kind",
    "Mailer",
    "MailSendError",
    "MemoryMailer",
    "Message",
    "SesMailer",
    "TokenError",
    "Unsubscribe",
    "UnsubscribeLinks",
    "UnsubscribeTokens",
    "claim_delivery",
    "compose",
    "configure_mail",
    "defer_daily",
    "due_milestones",
    "handle_event",
    "is_send_slot",
    "install_notifications",
    "mail_config",
    "mail_config_from_env",
    "next_daily_run",
    "notice_days",
    "queue_event",
    "receivable",
    "schedule_clock_notices",
    "send_clock_notices",
    "send_due_digest",
    "LawNotice",
    "send_law_notices",
    "send_weekly_summary",
]
