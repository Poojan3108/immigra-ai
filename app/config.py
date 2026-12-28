from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    # SecretStr keeps these values out of logs and error messages.
    groq_api_key: SecretStr | None = None
    supabase_url: str | None = None
    supabase_anon_key: SecretStr | None = None
    supabase_service_role_key: SecretStr | None = None
    database_url: SecretStr | None = None
    # Reminder emails (T1.11). "log" sends nothing, for use until a provider is chosen.
    email_provider: str = "log"
    resend_api_key: SecretStr | None = None
    email_from: str | None = None
    app_url: str = "http://localhost:8000"
    # The scheduler sends this to start the reminder run. Unset means the run can't be started over the web.
    cron_secret: SecretStr | None = None
    # A free api.data.gov key, for finding court opinions to review (R1.4). Unset uses the shared test key.
    govinfo_api_key: SecretStr | None = None
    # Where watcher alarms go (A1.12). Unset means alarms are only logged.
    admin_email: str | None = None


settings = Settings()
