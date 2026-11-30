from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DDNS_", env_file=".env", extra="ignore")

    # Xynta HostFact API settings
    xynta_api_url: str = "https://api.xynta.com/"
    xynta_api_user_id: str = "User_ID"
    xynta_api_ip_hash: str = "IP_Hash_as_created_in_portal"

    # Timeout (seconds) for each Xynta API request
    xynta_timeout: float = 10.0
    # Total attempts per Xynta API call on timeouts, connection errors and 5xx responses
    xynta_max_attempts: int = 3
    # Initial delay (seconds) between attempts; doubles after each failed attempt
    xynta_retry_backoff: float = 1.0

    # Path to the DDNS clients config file
    config_file: str = "/app/config.yml"

    # Enable verbose logging of Xynta API payloads and responses
    verbose: bool = False

    # Uvicorn server settings
    uvicorn_host: str = "0.0.0.0"
    uvicorn_port: int = 8000
    uvicorn_forwarded_allow_ips: str = "*"


settings = Settings()
