"""Settings, read from the environment (or a .env file beside the app in development)."""

import re
from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = Field(default="development", pattern="^(development|test|production)$")
    database_url: str
    # Signs access tokens. 32+ random bytes; rotate by deploying a new value.
    jwt_secret: str = Field(min_length=32)
    # Fernet key (urlsafe base64, 32 bytes) that encrypts staff TOTP secrets at rest.
    totp_encryption_key: str
    # Keys the HMAC of supplier one-time codes (codes are never stored in clear).
    otp_secret: str = Field(min_length=32)
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    cors_origins: list[str] = []
    totp_issuer: str = "Sribees Supply"
    # Staff two-step sign-in (same rule as Finance: off only without real data).
    two_factor: bool = True
    allow_production_without_2fa: bool = False

    # ---- SRIBEESonline link (catalogue mirror). Internal address, never the public one.
    online_api_url: str = ""
    # The worker refreshes Online's products and branches this often (0 = never).
    online_sync_hours: int = 6
    # Bearer token for Online's /internal/supply/* routes (Online keeps only its SHA-256).
    online_service_token: str = ""
    # Add received goods to the shop's stock (POST /internal/supply/receipts; Online must
    # have SUPPLY_STOCK_IN_ENABLED). Receipts saved while this is off are never sent.
    online_stock_in: bool = False
    # Send every stock batch (expiry, on hand, base price) to Online's Super Admin branch
    # report this often, in minutes; 0 = never (owner 2026-12-05). Reads only.
    online_batch_report_minutes: int = Field(default=15, ge=0, le=1440)
    # Fulfilment partner (plan P3): send the partner's stock counts, its customer prices and
    # whether a branch's partner is working to Online (Online must have
    # SUPPLY_PARTNER_ENABLED). Off = the partner still gets its orders; Online's figures for
    # Other Products stay as staff set them.
    online_partner_sync: bool = False
    # Automatic draft orders: the hour (Sri Lanka) of the daily run; -1 = no daily run.
    reorder_daily_hour: int = Field(default=7, ge=-1, le=23)
    # Pack scan (phase E): SHA-256 of the token Online presents on /internal/online/*
    # (empty = 404), the peers it may come from, and how often the worker reads Online's
    # order events (delivered / cancelled / returned) from /internal/supply/events.
    online_pick_token_sha256: str = ""
    online_pick_allowed_ips: str = ""
    online_events_poll_seconds: int = 20
    # A missing seq (a transaction not yet committed on Online) is waited for this long
    # before Supply reads past it (review #1, same rule as Finance's feeds).
    online_events_gap_grace_seconds: int = 120

    # Who approves a submitted supplier order: "local" = the owner in Supply (until Finance
    # is live, QUESTIONS.md #9); "finance" = Finance's PO approval answers through the outbox.
    order_approval: str = Field(default="local", pattern="^(local|finance)$")
    # ---- Finance link (docs/plans/joint-go-live.md, phase A) ----
    # SHA-256 (hex) of the token Finance presents on /internal/finance/*; empty = 404.
    finance_service_token_sha256: str = ""
    # Comma-separated IPs/CIDRs allowed to call /internal/finance/* (empty = any peer).
    finance_allowed_ips: str = ""
    # Where Supply reads Finance's answers (internal address) and the token it presents.
    finance_api_url: str = ""
    finance_feed_token: str = ""
    finance_feed_poll_seconds: int = 15
    finance_feed_gap_grace_seconds: int = 120

    # ---- supplier app alerts (FCM HTTP v1). The Google service-account JSON (the same
    # account Online sends with); empty = no alerts (the Orders tab still shows orders).
    fcm_credentials_json: str = ""
    push_poll_seconds: int = 10
    push_gap_grace_seconds: int = 120

    # A supplier's delivery charge on accepting may be at most this % of the goods total
    # (the owner approved the goods, not an open-ended charge).
    delivery_charge_max_pct: int = 25

    # ---- supplier app (phone + SMS one-time code) ----
    # A supplier signs in rarely on their own phone; SMS costs money, so the session is long.
    supplier_refresh_days: int = 90
    otp_minutes: int = 5
    otp_max_attempts: int = 5  # wrong codes before a code dies
    otp_resend_seconds: int = 60
    otp_max_per_phone_hour: int = 5  # per number from one address
    otp_max_per_phone_hour_total: int = 10  # per number from everywhere
    otp_max_per_ip_hour: int = 20
    # "fake" keeps codes in memory (tests, development); "textlk" sends real SMS.
    sms_provider: str = Field(default="fake", pattern="^(fake|textlk)$")
    textlk_api_token: str = ""
    textlk_sender_id: str = ""
    textlk_base_url: str = "https://app.text.lk/api/v3"
    # Development only: this code always works for registered numbers, so nobody needs
    # an SMS on the dev server. Refused in production.
    dev_fixed_otp: str = ""
    # Owner decision 2026-11-28: named numbers that sign in with a fixed code and never get
    # an SMS, ALSO in production (a shared shop phone). "+94700000000:123456,+947...:654321".
    # Only these exact numbers; every other number keeps the SMS code.
    fixed_otp_logins: str = ""

    @property
    def fixed_otp_map(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for part in self.fixed_otp_logins.split(","):
            if part.strip():
                phone, _, code = part.strip().partition(":")
                out[phone.strip()] = code.strip()
        return out

    @model_validator(mode="after")
    def _production_rules(self) -> "Settings":
        if self.environment == "production":
            if not self.two_factor and not self.allow_production_without_2fa:
                raise ValueError("TWO_FACTOR cannot be off in production "
                                 "(unless ALLOW_PRODUCTION_WITHOUT_2FA=true)")
            if self.sms_provider == "fake":
                raise ValueError("SMS_PROVIDER=fake is not allowed in production")
            if self.dev_fixed_otp:
                raise ValueError("DEV_FIXED_OTP is not allowed in production")
        if self.dev_fixed_otp and not (self.dev_fixed_otp.isdigit()
                                       and len(self.dev_fixed_otp) == 6):
            raise ValueError("DEV_FIXED_OTP must be 6 digits")
        for phone, code in self.fixed_otp_map.items():
            if not re.fullmatch(r"\+947\d{8}", phone) or not re.fullmatch(r"\d{6}", code):
                raise ValueError("FIXED_OTP_LOGINS must be +947XXXXXXXX:6digits, comma separated")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
