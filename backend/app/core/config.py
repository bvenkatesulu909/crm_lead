"""Application configuration, read from environment variables (and an optional .env file).

Every setting has the prefix ``CRM_`` in the environment, e.g. ``CRM_LOG_LEVEL=DEBUG``.
Invalid values stop the application at startup instead of failing later at runtime.
"""

import re
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# An OpenRouter / OpenAI-style model name, e.g. google/gemma-4-31b-it:free.
_MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9._-]+)?(:[A-Za-z0-9._-]+)?")

Environment = Literal["development", "test", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

_ENV_CONFIG = SettingsConfigDict(
    env_prefix="CRM_",
    env_file=".env",
    env_file_encoding="utf-8",
    extra="ignore",
)
_DATABASE_URL_PREFIX = "postgresql+psycopg://"


def _require_postgres_url(value: SecretStr) -> SecretStr:
    # SecretStr keeps the password out of logs, error messages and repr().
    if not value.get_secret_value().startswith(_DATABASE_URL_PREFIX):
        raise ValueError(f"Database URLs must start with {_DATABASE_URL_PREFIX!r}.")
    return value


class Settings(BaseSettings):
    model_config = _ENV_CONFIG

    app_name: str = "crm-lead-api"
    environment: Environment = "development"
    log_level: LogLevel = "INFO"
    docs_enabled: bool = True

    # NoDecode lets us write a plain comma-separated list in .env instead of JSON.
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # Connection used by the running API (the restricted app role). Required.
    database_url: SecretStr
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout_seconds: float = Field(default=10, gt=0)
    # Any single SQL statement running longer than this is cancelled by PostgreSQL.
    db_statement_timeout_ms: int = Field(default=15_000, ge=100)

    _check_database_url = field_validator("database_url")(_require_postgres_url)

    # OpenID Connect (Keycloak). Access tokens must be issued by exactly this issuer and
    # name this audience. Required: there is no way to run the API without token checks.
    oidc_issuer: str
    oidc_audience: str = "crm-api"
    # Where the issuer publishes its public signing keys. Defaults to Keycloak's standard path.
    oidc_jwks_url: str | None = None
    # Tolerated clock difference between Keycloak and this server when checking exp/nbf/iat.
    oidc_clock_skew_seconds: int = Field(default=30, ge=0, le=120)

    # User administration through Keycloak's admin API (ADR 0004). The "crm-user-admin" client
    # may only manage users of the CRM realm. Without a secret, user administration answers 503
    # and everything else keeps working.
    keycloak_admin_client_id: str = "crm-user-admin"
    keycloak_admin_client_secret: SecretStr | None = None
    # Where the API sends its Keycloak ADMIN calls (create users, roles, set-password e-mails), e.g.
    # http://keycloak:8080 inside the one-server stack, whose proxy closes /admin to the internet
    # (ADR 0021). Empty = the host of oidc_issuer. Tokens always come from oidc_issuer.
    identity_admin_url: str | None = None
    # Where invited people land after setting their password (the web app's login page).
    web_app_url: str = "http://localhost:3000"
    # Lifetime of set-your-password links sent by e-mail.
    invite_link_lifespan_seconds: int = Field(default=72 * 3600, ge=3600, le=14 * 24 * 3600)

    # AI runtime: "anthropic" (default, existing behaviour) or "deepseek" (OpenAI-compatible).
    # "fake" = a scripted model for tests and local demos (no key); refused in production.
    ai_provider: Literal["anthropic", "deepseek", "fake"] = "anthropic"
    # AI assistant (ADR 0003). Without a key the assistant answers 503 and the portal hides it.
    # The key stays on the server; customers' questions and the tool results the assistant
    # reads are sent to the selected provider.
    anthropic_api_key: SecretStr | None = None
    # Needed only for user-level keys (sk-ant-usr-...): Anthropic then requires the workspace
    # to bill and log requests to. Workspace keys (sk-ant-api...) don't need it. Not a secret.
    anthropic_workspace_id: str | None = Field(default=None, pattern=r"^wrkspc_[A-Za-z0-9]+$")
    assistant_model: str = "claude-opus-5-5"
    assistant_max_tokens: int = Field(default=1024, ge=128, le=8192)
    # Tool calls the model may make while answering one message.
    assistant_max_tool_rounds: int = Field(default=6, ge=1, le=20)
    assistant_messages_per_hour: int = Field(default=30, ge=1, le=1000)
    assistant_timeout_seconds: float = Field(default=60, gt=0, le=300)
    # Staff assistant conversations (ADR 0023) are deleted after this many quiet hours.
    staff_conversation_retention_hours: int = Field(default=24, ge=1, le=24 * 30)
    # DeepSeek (OpenAI-compatible API). Key stays in the environment; never logged or committed.
    deepseek_api_key: SecretStr | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    # Optional, for OpenRouter: up to 2 more model names (comma-separated) tried in order when the
    # first one is down, rate-limited or refuses. Sent as OpenRouter's "models" list; empty = off.
    # Plain DeepSeek does not know the list, so leave it empty there.
    deepseek_fallback_models: str = Field(default="", max_length=400)
    # Public website chat (ADR 0013). Off unless BOTH the tenant slug and the server key are set.
    # The key is shared only by the API and the Next.js server; browsers never see it.
    public_chat_tenant_slug: str | None = None
    public_chat_server_key: SecretStr | None = None
    # "fake" answers without any model (tests and local demos) and is refused in production.
    public_chat_provider: Literal["deepseek", "anthropic", "fake"] = "deepseek"
    public_chat_messages_per_ip_hour: int = Field(default=20, ge=1, le=10_000)
    public_chat_sessions_per_ip_hour: int = Field(default=3, ge=1, le=1_000)
    public_chat_messages_per_session: int = Field(default=30, ge=1, le=500)
    # A ceiling on the model bill: visitor messages per organisation per day.
    public_chat_messages_per_day: int = Field(default=500, ge=1, le=1_000_000)
    # Conversations that never became a lead are deleted after this many quiet days (privacy).
    public_chat_retention_days: int = Field(default=30, ge=1, le=3650)
    # The voice receptionist on the website (ADR 0038). The organisation's switch is the registry
    # entry "receptionist" (off until an administrator switches it on); these are the limits.
    receptionist_max_call_seconds: int = Field(default=300, ge=30, le=3600)  # 5 minutes a call
    receptionist_max_turns: int = Field(default=12, ge=1, le=100)
    receptionist_calls_per_ip_day: int = Field(default=3, ge=1, le=1000)
    # The organisation's caps on estimated server speech, per UTC day and per calendar month.
    receptionist_minutes_per_day: int = Field(default=60, ge=1, le=100_000)
    receptionist_minutes_per_month: int = Field(default=600, ge=1, le=1_000_000)
    # The version of the notice the visitor reads before the microphone opens; raise it when the
    # words change. The page sends the version it showed and it is stored with the conversation.
    receptionist_notice_version: int = Field(default=1, ge=1, le=10_000)
    # One spoken turn is a few seconds of audio; anything bigger is refused unread.
    # Callback requests (proposals a manager approves): how many may wait at once for the whole
    # website (they all come from the Automation identity) and how many per hour.
    receptionist_callbacks_waiting: int = Field(default=100, ge=1, le=10_000)
    receptionist_callbacks_per_hour: int = Field(default=60, ge=1, le=10_000)
    receptionist_max_audio_bytes: int = Field(default=2 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    # Server-side speech gateway (STT/TTS), OpenAI-compatible audio API. Disabled without a key.
    voice_enabled: bool = True
    voice_provider: Literal["openai", "elevenlabs", "local", "fake"] = "openai"
    # Local mode: Whisper model size, path to a Piper .onnx voice, and the piper executable.
    voice_piper_command: str = "piper"
    voice_api_key: SecretStr | None = None
    voice_base_url: str = "https://api.openai.com/v1"
    voice_stt_model: str = "gpt-4o-mini-transcribe"
    voice_tts_model: str = "gpt-4o-mini-tts"
    voice_tts_voice: str = "alloy"
    voice_max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    # Voice conversation (ADR 0023). The browser engine lets Google/Apple/Microsoft hear the audio:
    # fine for fictional demo data, switched OFF before real customers' data (go-live checklist).
    voice_browser_engine: bool = True
    # Server speech minutes per organisation per month (estimated; the registry entry "voice").
    voice_monthly_minutes: int = Field(default=300, ge=1, le=1_000_000)

    # Knowledge-base embeddings (ADR 0010). A local ONNX model (fastembed) - text never leaves
    # the machine for indexing. Changing the model later means re-embedding every chunk.
    embeddings_model: str = "BAAI/bge-small-en-v1.5"
    embeddings_dimensions: int = Field(default=384, ge=1)
    embeddings_cache_dir: str | None = None

    # Retrieval (RAG R3, ADR 0011 starting settings; R5 tunes them with measurements).
    knowledge_candidates: int = Field(default=40, ge=5, le=200)
    knowledge_rrf_k: int = Field(default=60, ge=1, le=1000)
    knowledge_top_k: int = Field(default=5, ge=1, le=20)
    # Calibrated on 100 free cases (80 answerable / 20 unanswerable, 2026-10-21):
    # unanswerable max 0.620, answerable min 0.658 -> 0.64 keeps 100% of positives and rejects
    # 100% of negatives on that set. Re-calibrate whenever the embedding model or corpus changes.
    knowledge_min_similarity: float | None = Field(default=0.64, ge=0.0, le=1.0)
    # Cross-encoder reranker: re-scores the RRF top candidates, then the top-k is returned.
    # Measured 2026-10-21 on 13 free cases / 8 demo documents: hit@5/MRR gain +0.000. ADR 0011
    # says keep it off until a larger eval shows a measured gain, so the default is now False.
    # Flip to true for an experiment; it soft-fails to RRF order if the local model cannot load.
    knowledge_reranker_enabled: bool = False
    knowledge_reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    knowledge_rerank_candidates: int = Field(default=10, ge=1, le=50)

    # S3-compatible file store (ADR 0005; SeaweedFS locally). Without keys, features that store
    # files answer 503 and everything else keeps working.
    files_s3_endpoint: str = Field(default="127.0.0.1:9333", pattern=r"^[A-Za-z0-9.\-]+:\d{1,5}$")
    # The address a BROWSER uses to reach the store (signed links, ADR 0025). Empty = the same as
    # files_s3_endpoint, which is right when the API and the browser see the store at one address.
    files_s3_public_endpoint: str = Field(default="", pattern=r"^([A-Za-z0-9.\-]+:\d{1,5})?$")
    files_s3_secure: bool = False
    files_s3_access_key: SecretStr | None = None
    files_s3_secret_key: SecretStr | None = None
    files_s3_bucket: str = Field(
        default="crm-files", pattern=r"^[a-z0-9][a-z0-9.\-]{1,61}[a-z0-9]$"
    )
    # Largest file the API will store or serve.
    files_max_bytes: int = Field(default=20 * 1024 * 1024, ge=1024, le=200 * 1024 * 1024)
    # Direct uploads (ADR 0025): how many one person may START per hour, and how long a started
    # upload may wait for "finish" (the signed link itself lives five minutes).
    files_uploads_per_user_hour: int = Field(default=60, ge=1, le=10_000)
    files_upload_finish_minutes: int = Field(default=60, ge=5, le=1440)

    # Call recordings (ADR 0030): large audio files go straight to the store, so their own size
    # limit applies (the usual files_max_bytes does not). A recording may be at most
    # ``calls_max_minutes`` long (checked by the worker, step CA2) and the audio is deleted after
    # ``calls_retention_days`` (the transcript stays with the lead).
    calls_max_bytes: int = Field(default=100 * 1024 * 1024, ge=1024 * 1024, le=500 * 1024 * 1024)
    calls_max_minutes: int = Field(default=60, ge=1, le=240)
    calls_retention_days: int = Field(default=90, ge=1, le=3650)
    calls_uploads_per_user_hour: int = Field(default=20, ge=1, le=1_000)
    calls_uploads_per_tenant_day: int = Field(default=300, ge=1, le=100_000)
    calls_upload_finish_minutes: int = Field(default=180, ge=5, le=1440)
    # Property photo enhancer (ADR 0039). ``photo_enhancer_disabled`` is the platform-wide switch;
    # the limits are counted before a job is queued; the worker refuses a photo that would need
    # more than ``photo_enhancer_max_memory_mb`` (about 12 bytes per pixel) or more than
    # ``photo_enhancer_max_seconds`` of work.
    photo_enhancer_disabled: bool = False
    photo_enhancements_per_user_hour: int = Field(default=30, ge=1, le=1_000)
    photo_enhancements_per_tenant_day: int = Field(default=500, ge=1, le=100_000)
    photo_enhancements_per_original: int = Field(default=5, ge=1, le=50)
    photo_enhancer_max_memory_mb: int = Field(default=600, ge=50, le=4_000)
    photo_enhancer_max_seconds: int = Field(default=60, ge=5, le=600)
    photo_previews_per_minute: int = Field(default=30, ge=1, le=600)
    # The worker (step CA2): a Whisper-class transcription model that gives timestamps (the
    # voice model for chat replies does not), the month's minutes per organisation (estimated
    # from the audio length), the ffmpeg / ffprobe programs and a time limit for one cleaning.
    calls_stt_model: str = "whisper-1"
    calls_monthly_minutes: int = Field(default=600, ge=1, le=1_000_000)
    calls_ffmpeg_command: str = "ffmpeg"
    calls_ffprobe_command: str = "ffprobe"
    calls_clean_timeout_seconds: int = Field(default=900, ge=30, le=7200)
    # "fake" = no ffmpeg and no speech vendor: a fixed fictional transcript (tests and local demos);
    # refused in production.
    calls_engine: Literal["real", "fake"] = "real"

    # Outgoing e-mail via SMTP (ADR 0005). Locally Mailpit catches everything (127.0.0.1:2525).
    smtp_host: str = "127.0.0.1"
    smtp_port: int = Field(default=2525, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    smtp_timeout_seconds: float = Field(default=15, gt=0, le=120)
    mail_from: str = Field(default="CRM <no-reply@crm.localhost>", min_length=3, max_length=200)
    # Communication Center (ADR 0012): e-mails one person may send per hour - a guard against
    # mistakes, not a marketing tool.
    communication_emails_per_hour: int = Field(default=200, ge=1, le=10_000)
    # Approval queue for AI-proposed actions (ADR 0014): days until a pending proposal expires,
    # and how many may wait per person (a looping model can't flood the queue).
    agent_action_expiry_days: int = Field(default=7, ge=1, le=90)
    agent_action_pending_per_user: int = Field(default=20, ge=1, le=1_000)

    # Marketing e-mail (ADR 0043, MK1): the key that signs unsubscribe links. Without it no link
    # can be made or accepted. At least 32 characters; changing it makes every old link refuse.
    unsubscribe_secret: SecretStr | None = None
    # How long a signed link stays valid (days). Long on purpose: people unsubscribe from old mail.
    unsubscribe_link_days: int = Field(default=730, ge=1, le=3_650)

    # Marketing sending (ADR 0043, MK4): how much one organisation may send, and when. Quiet hours
    # are India time; a start equal to the end means no quiet hours.
    marketing_hourly_limit: int = Field(default=200, ge=1, le=100_000)
    marketing_daily_limit: int = Field(default=1_000, ge=1, le=1_000_000)
    marketing_quiet_start_hour: int = Field(default=21, ge=0, le=23)
    marketing_quiet_end_hour: int = Field(default=8, ge=0, le=23)
    # Sprint 4 (owner's option A): a campaign may be started only when this is ON, and then it is
    # mailed to the LOCAL test inbox only (the mail server must be this PC). Off by default and
    # refused in production, so the real server (real mail provider) can never send a campaign.
    marketing_local_sending: bool = False
    # How many messages one sending step handles, and how long the worker waits between steps.
    marketing_batch_size: int = Field(default=50, ge=1, le=1_000)
    marketing_batch_pause_seconds: int = Field(default=30, ge=1, le=3_600)
    # The most people one campaign may start with (a local test, not a mass mailing).
    marketing_max_recipients: int = Field(default=2_000, ge=1, le=100_000)
    # The public address of the API, for the one-click unsubscribe header in campaign mail.
    api_public_url: str = "http://127.0.0.1:8000/api/v1"

    # UPI payments through Razorpay payment links (ADR 0031). ``off`` (the default) means no
    # provider: links can't be created and the webhook refuses everything. ``fake`` runs the whole
    # flow inside the CRM with no network (tests, demos; refused in production). ``test`` uses
    # Razorpay's test keys. ``live`` also needs ``razorpay_go_live`` - the owner's explicit
    # "go live" (ADR 0007).
    # The three secrets are never logged; the webhook secret is NOT the API key secret.
    razorpay_mode: Literal["off", "fake", "test", "live"] = "off"
    razorpay_go_live: bool = False
    razorpay_key_id: str | None = Field(default=None, max_length=80)
    razorpay_key_secret: SecretStr | None = None
    razorpay_webhook_secret: SecretStr | None = None
    razorpay_link_expiry_days: int = Field(default=7, ge=1, le=90)
    razorpay_links_per_user_hour: int = Field(default=30, ge=1, le=1_000)
    # The largest balance one UPI link may ask for. Razorpay refuses amounts above the account's own
    # per-payment maximum; checking first lets the CRM say why. Raise it if Razorpay raised yours.
    razorpay_max_link_rupees: Decimal = Field(
        default=Decimal("500000"), gt=0, le=Decimal("1000000000")
    )

    # Proposal decks (ADR 0032): decks one person may ask for per hour.
    proposal_decks_per_user_hour: int = Field(default=30, ge=1, le=1_000)

    # Live web check (ADR 0019). Sources are OFF until listed here (comma-separated keys from the
    # catalogue); ``webcheck_demo`` switches on the fictional demo sources served inside the CRM
    # (never in production). ``webcheck_disabled`` is the platform-wide kill switch.
    webcheck_disabled: bool = False
    webcheck_sources: str = Field(default="", max_length=500)
    webcheck_demo: bool = False
    webcheck_per_user_hour: int = Field(default=10, ge=1, le=1_000)
    webcheck_per_tenant_day: int = Field(default=200, ge=1, le=100_000)
    # Company details from a company's own website (ADR 0026): asks per person per hour
    # and per organisation per day (the platform switch and the demo are the web check's).
    company_details_per_user_hour: int = Field(default=20, ge=1, le=1_000)
    company_details_per_tenant_day: int = Field(default=300, ge=1, le=100_000)
    # The Qualifier (docs/qualifier.md): at most this many assessments of one lead per hour, by
    # one person per hour, and by one organisation per day.
    qualifier_per_lead_hour: int = Field(default=1, ge=1, le=100)
    qualifier_per_user_hour: int = Field(default=20, ge=1, le=1_000)
    qualifier_per_tenant_day: int = Field(default=300, ge=1, le=100_000)
    # Custom agents (ADR 0034): runs per record per hour, per person per hour and per
    # organisation per day. The platform sets them; an agent's definition cannot raise them.
    custom_agent_per_record_hour: int = Field(default=1, ge=1, le=100)
    custom_agent_per_user_hour: int = Field(default=20, ge=1, le=1_000)
    custom_agent_per_tenant_day: int = Field(default=200, ge=1, le=100_000)
    # Call notes (ADR 0035): drafts per recording per day, per person per hour and per
    # organisation per day.
    call_notes_per_recording_day: int = Field(default=3, ge=1, le=100)
    call_notes_per_user_hour: int = Field(default=20, ge=1, le=1_000)
    call_notes_per_tenant_day: int = Field(default=100, ge=1, le=100_000)
    # The video-script drafter (ADR 0041, VB4): how often it may run.
    video_brief_per_lead_hour: int = Field(default=3, ge=1, le=100)
    video_brief_per_tenant_day: int = Field(default=100, ge=1, le=100_000)
    # Saved video scripts (ADR 0041): how many one person may save per hour.
    video_scripts_per_user_hour: int = Field(default=30, ge=1, le=1_000)
    # The optional lead agent (ADR 0022): how often it may run.
    lead_agent_per_lead_hour: int = Field(default=1, ge=1, le=100)
    lead_agent_per_tenant_day: int = Field(default=200, ge=1, le=100_000)
    # The deck writer (ADR 0032 Amendment A, PD7): drafts of the summary slide.
    deck_writer_per_quote_hour: int = Field(default=3, ge=1, le=100)
    deck_writer_per_tenant_day: int = Field(default=100, ge=1, le=100_000)
    # The deal desk (ADR 0024): reviews per deal per hour and per organisation per day.
    deal_desk_per_deal_hour: int = Field(default=1, ge=1, le=100)
    deal_desk_per_tenant_day: int = Field(default=200, ge=1, le=100_000)
    # Deal risk (ADR 0037): on-demand recomputes per person per hour.
    deal_risk_recompute_per_user_hour: int = Field(default=30, ge=1, le=1000)
    # The optional deal risk coach (ADR 0037, DR5): per deal per hour, per organisation per day.
    deal_risk_coach_per_deal_hour: int = Field(default=1, ge=1, le=100)
    deal_risk_coach_per_tenant_day: int = Field(default=200, ge=1, le=100_000)
    # Account research (ADR 0024): briefs per account per hour and per organisation per day.
    account_research_per_account_hour: int = Field(default=1, ge=1, le=100)
    account_research_per_tenant_day: int = Field(default=200, ge=1, le=100_000)
    # Batch account research (ADR 0042). The cap can be lowered, never raised above 100.
    research_batch_max: int = Field(default=100, ge=1, le=100)
    research_batch_running_per_person: int = Field(default=1, ge=1, le=10)
    research_batch_running_per_tenant: int = Field(default=2, ge=1, le=50)
    research_batch_per_person_day: int = Field(default=5, ge=1, le=100)
    # The most one account's research can read in (tokens): what the hard cap is built from.
    research_batch_worst_input_tokens: int = Field(default=8000, ge=500, le=100_000)
    # Let the lead agent look at every new website lead as the Automation identity. Off by default;
    # read when the worker starts. The agent's own switch (also off by default), budget and limits
    # still apply.
    lead_agent_auto_web_leads: bool = False
    # Assess every new website lead as soon as the chat saves it, as the Automation identity.
    # Off by default; read when the worker starts. The agent switch, the budget and the limits
    # above still apply.
    qualifier_auto_web_leads: bool = False

    # Automatic follow-up drafts (ADR 0036). The platform switch: True stops every organisation's
    # scan at once, whatever its own settings say (an organisation's own switch is in its policy).
    follow_ups_disabled: bool = False

    # Proposals from an outside AI client (ADR 0020): which verified applications may create
    # them (comma separated) and how many one person may make per hour through them.
    external_proposal_clients: str = Field(default="crm-mcp", max_length=200)
    mcp_proposals_per_hour: int = Field(default=5, ge=1, le=1_000)

    # Background worker (outbox jobs, ADR 0005).
    worker_poll_seconds: float = Field(default=2, gt=0, le=60)
    worker_max_attempts: int = Field(default=5, ge=1, le=20)
    # A worker that has not updated its heartbeat for this long is considered dead.
    worker_heartbeat_max_age_seconds: int = Field(default=120, ge=10, le=3600)

    # --- Operations (R6): metrics, tracing, AI cost. All environment-driven. ---
    # Prometheus metrics are served only on the token-protected /api/v1/internal/metrics route.
    # When no token is configured the route answers 404 (never public by accident).
    metrics_enabled: bool = True
    metrics_token: SecretStr | None = None
    # OpenTelemetry is a no-op unless both are set (no collector required to run the app).
    otel_enabled: bool = False
    otel_endpoint: str | None = None
    otel_service_name: str = "crm-lead-api"
    otel_sample_ratio: float = Field(default=0.1, ge=0.0, le=1.0)
    # Price per 1M tokens, used only to ESTIMATE cost (model prices change; set from the provider).
    # Decimal like all money (BP-20): "0.28" stays 0.28, never 0.28000000000000003.
    ai_input_price_per_million: Decimal = Field(default=Decimal(0), ge=0)
    ai_output_price_per_million: Decimal = Field(default=Decimal(0), ge=0)
    # AI governance (ADR 0016). The platform switch refuses EVERY AI call for every organisation
    # (a leaked key, a runaway); the default budget is tokens per agent and organisation per month
    # for agents nobody has configured. There is no "unlimited": a cap is always in force.
    ai_disabled: bool = False
    agent_default_monthly_tokens: int = Field(default=2_000_000, ge=1, le=10_000_000_000)
    # Sentinel (ADR 0017): thresholds of the second check on AI proposals.
    sentinel_proposals_per_hour: int = Field(default=10, ge=1, le=1000)
    sentinel_assignments_per_hour: int = Field(default=3, ge=1, le=1000)
    sentinel_busy_record_per_day: int = Field(default=3, ge=2, le=100)
    # Workflow rules (ADR 0006): automatic actions per organisation per hour, at most.
    workflow_actions_per_hour: int = Field(default=500, ge=1, le=100_000)

    @field_validator("oidc_issuer")
    @classmethod
    def _validate_issuer(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.netloc or value.endswith("/"):
            raise ValueError("oidc_issuer must be an absolute URL without a trailing slash.")
        return value

    @field_validator("identity_admin_url")
    @classmethod
    def _validate_identity_admin_url(cls, value: str | None) -> str | None:
        if not value:
            return None
        parts = urlsplit(value)
        if (
            parts.scheme not in ("http", "https")
            or not parts.netloc
            or parts.path
            or parts.query
            or parts.fragment
        ):
            raise ValueError(
                "identity_admin_url must be http(s)://host[:port] with nothing after it."
            )
        return value

    @model_validator(mode="after")
    def _production_requires_https(self) -> "Settings":
        if self.environment == "production" and not self.oidc_issuer.startswith("https://"):
            raise ValueError("In production the OIDC issuer must use https://.")
        return self

    @model_validator(mode="after")
    def _production_requires_secure_transport(self) -> "Settings":
        if self.environment == "production" and not self.files_s3_secure:
            raise ValueError("In production the file store must use HTTPS (files_s3_secure).")
        return self

    @model_validator(mode="after")
    def _razorpay_is_safe(self) -> "Settings":
        if self.razorpay_mode == "off":
            return self
        if self.razorpay_mode == "fake":
            if self.environment == "production":
                raise ValueError("The fake payment provider can't be used in production.")
            return self
        if self.razorpay_mode == "live" and not self.razorpay_go_live:
            raise ValueError("Razorpay live mode needs razorpay_go_live (the owner's go-live).")
        if self.razorpay_mode == "test" and (self.razorpay_key_id or "").startswith("rzp_live_"):
            raise ValueError("Razorpay test mode can't use a live key.")
        if self.razorpay_mode == "live" and not (self.razorpay_key_id or "").startswith(
            "rzp_live_"
        ):
            raise ValueError("Razorpay live mode needs a live key.")
        if not (self.razorpay_key_id and self.razorpay_key_secret and self.razorpay_webhook_secret):
            raise ValueError(
                "Razorpay needs razorpay_key_id, razorpay_key_secret and razorpay_webhook_secret."
            )
        return self

    @model_validator(mode="after")
    def _webcheck_demo_is_not_for_production(self) -> "Settings":
        if self.environment == "production" and self.webcheck_demo:
            raise ValueError("The demo web check sources can't be used in production.")
        return self

    @model_validator(mode="after")
    def _public_chat_is_safe(self) -> "Settings":
        if self.environment == "production" and self.marketing_local_sending:
            raise ValueError(
                "Local test sending of campaigns (marketing_local_sending) "
                "can't be used in production."
            )
        if self.environment == "production" and self.public_chat_provider == "fake":
            raise ValueError("The fake public chat provider can't be used in production.")
        if self.environment == "production" and self.voice_provider == "fake":
            raise ValueError(
                "The fake speech provider (voice_provider) can't be used in production."
            )
        if self.environment == "production" and self.calls_engine == "fake":
            raise ValueError("The fake call engine (calls_engine) can't be used in production.")
        if self.environment == "production" and self.ai_provider == "fake":
            raise ValueError(
                "The fake assistant provider (ai_provider) can't be used in production."
            )
        key = self.public_chat_server_key
        if key is not None and len(key.get_secret_value()) < 32:
            raise ValueError("public_chat_server_key must be at least 32 characters long.")
        signing = self.unsubscribe_secret
        if signing is not None and len(signing.get_secret_value()) < 32:
            raise ValueError("unsubscribe_secret must be at least 32 characters long.")
        return self

    @property
    def public_chat_enabled(self) -> bool:
        return bool(self.public_chat_tenant_slug) and self.public_chat_server_key is not None

    @property
    def files_configured(self) -> bool:
        return self.files_s3_access_key is not None and self.files_s3_secret_key is not None

    @property
    def keycloak_base_url(self) -> str:
        """http://host:port of Keycloak for admin calls: identity_admin_url when set, else the
        issuer's host (".../realms/<realm>")."""
        return self.identity_admin_url or self.oidc_issuer.split("/realms/")[0]

    @property
    def keycloak_realm(self) -> str:
        return self.oidc_issuer.rsplit("/realms/", 1)[1]

    @property
    def resolved_jwks_url(self) -> str:
        return self.oidc_jwks_url or f"{self.oidc_issuer}/protocol/openid-connect/certs"

    @field_validator(
        "anthropic_api_key",
        "deepseek_api_key",
        "public_chat_tenant_slug",
        "public_chat_server_key",
        "voice_api_key",
        "keycloak_admin_client_secret",
        "anthropic_workspace_id",
        "files_s3_access_key",
        "files_s3_secret_key",
        "smtp_username",
        "smtp_password",
        "metrics_token",
        "unsubscribe_secret",
        "otel_endpoint",
        "embeddings_cache_dir",
        mode="before",
    )
    @classmethod
    def _empty_secret_is_none(cls, value: Any) -> Any:
        # "CRM_ANTHROPIC_API_KEY=" (copied from .env.example) means "not configured".
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("deepseek_fallback_models")
    @classmethod
    def _fallback_models_are_names(cls, value: str) -> str:
        names = [n.strip() for n in value.split(",") if n.strip()]
        if len(names) > 2:  # OpenRouter allows 3 models in all (main + 2)
            raise ValueError("deepseek_fallback_models: at most 2 (OpenRouter takes 3 in all).")
        for name in names:
            if len(name) > 100 or not _MODEL_NAME.fullmatch(name):
                raise ValueError(f"deepseek_fallback_models: {name!r} is not a model name.")
        return ",".join(names)

    @property
    def deepseek_fallback_model_list(self) -> list[str]:
        return [n for n in self.deepseek_fallback_models.split(",") if n]

    @field_validator("log_level", mode="before")
    @classmethod
    def _uppercase_log_level(cls, value: Any) -> Any:
        return value.upper() if isinstance(value, str) else value

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: Any) -> Any:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("cors_allowed_origins")
    @classmethod
    def _validate_origins(cls, origins: list[str]) -> list[str]:
        # The browser compares origins exactly, so anything other than scheme://host[:port]
        # would silently never match. A wildcard would let any website call the API.
        for origin in origins:
            if origin == "*":
                raise ValueError("Wildcard '*' is not allowed; list each origin explicitly.")
            parts = urlsplit(origin)
            if (
                parts.scheme not in ("http", "https")
                or not parts.netloc
                or parts.path
                or parts.query
                or parts.fragment
            ):
                raise ValueError(
                    f"Invalid CORS origin {origin!r}: use scheme://host[:port] "
                    "with no path and no trailing slash."
                )
        return origins


@lru_cache
def get_settings() -> Settings:
    """Load settings once per process."""
    return Settings()


class MigrationSettings(BaseSettings):
    """Settings for Alembic only: it connects as the schema owner role, not the app role."""

    model_config = _ENV_CONFIG

    migration_database_url: SecretStr

    _check_database_url = field_validator("migration_database_url")(_require_postgres_url)
