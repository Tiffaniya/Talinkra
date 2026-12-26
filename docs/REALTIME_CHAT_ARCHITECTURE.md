# Talinkra Phase 2 Real-Time Chat Architecture (Django Channels & WebSockets)

This document defines the planned Phase 2 upgrade from Talinkra's current database-backed messaging system (`communications.Conversation` and `communications.DirectMessage`) to real-time WebSocket delivery using **Django Channels**.

> Note: Phase 1 intentionally uses standard HTTP POST/GET views with server-side validation, spam rate-limiting, participant ownership enforcement, and notification generation. No WebSocket runtime dependencies are installed yet.

---

## 1. Architecture Overview

```
Browser (Candidate / Employer)
   │  wss://talinkra.com/ws/messages/<conversation_id>/
   ▼
ASGI Server (Daphne / Uvicorn)
   │
   ├── AuthMiddlewareStack + AllowedHostsOriginValidator
   ▼
ChatConsumer (channels.generic.websocket.AsyncWebsocketConsumer)
   │  1. Verify user.is_authenticated
   │  2. Verify conversation.is_participant(user) via database_sync_to_async
   │  3. Join group: f"chat_conv_{conversation_id}"
   ▼
Redis Channel Layer (channels_redis.core.RedisChannelLayer)
   │
   └── Broadcasts validated message payloads + typing/read events
```

---

## 2. Planned ASGI & Dependencies

- **Packages**: `channels>=4.0`, `channels-redis>=4.2`, `daphne>=4.1`
- **`config/asgi.py`**:
  Wrap `get_asgi_application()` with `ProtocolTypeRouter({"http": ..., "websocket": AllowedHostsOriginValidator(AuthMiddlewareStack(URLRouter(websocket_urlpatterns)))})`.
- **`settings.py`**:
  Add `CHANNEL_LAYERS` backed by Redis in production (`InMemoryChannelLayer` for local dev/tests).

---

## 3. Consumer & Security Contract

1. **Strict Object-Level Authorization**:
   On `connect()`, call `database_sync_to_async` to check `Conversation.objects.select_related('job__company').get(pk=conversation_id)` and verify `conversation.is_participant(self.scope['user'])`. Close with code `4403` if unauthorized.
2. **Shared Validation & Persistence**:
   Reuse `communications.services.send_direct_message(conversation=..., sender=..., body=...)` inside `database_sync_to_async` so spam throttling, duplicate message prevention, length validation (2–2000 chars), and `CandidateNotification` creation remain identical across HTTP and WebSocket channels.
3. **Read Receipts**:
   Support `mark_read` WebSocket frames updating `DirectMessage.is_read=True` and `read_at=timezone.now()` for `receiver=self.scope['user']`, broadcasting `read_receipt` to the room group.
4. **Graceful Degradation**:
   Frontend JS should connect via WebSocket when available and fall back to standard form POST / periodic refresh if the socket closes.
