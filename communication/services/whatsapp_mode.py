"""Effective handler mode for WhatsApp conversations."""

from __future__ import annotations

from communication.models import WhatsAppConversation, WhatsAppMessagingSettings


def effective_handler_mode(conversation: WhatsAppConversation) -> str:
    override = (conversation.handler_mode_override or "").strip()
    if override in (
        WhatsAppConversation.HandlerModeOverride.MUSE,
        WhatsAppConversation.HandlerModeOverride.BACKEND_AGENT,
        WhatsAppConversation.HandlerModeOverride.MANUAL,
    ):
        return override
    solo = WhatsAppMessagingSettings.get_solo()
    return solo.default_handler_mode


def muse_should_handle(conversation: WhatsAppConversation) -> bool:
    return effective_handler_mode(conversation) == WhatsAppConversation.HandlerModeOverride.MUSE