"""Error reports to Sentry, only when SENTRY_DSN is set. Everything is scrubbed first."""

import sentry_sdk

from app.config import Settings
from app.observability import scrub

RELEASE = "nxtrole-api@0.1.0"


def start(settings: Settings) -> bool:
    if settings.sentry_dsn is None:
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn.get_secret_value(),
        environment=settings.app_env,
        release=RELEASE,
        send_default_pii=False,
        include_local_variables=False,
        max_request_body_size="never",
        max_breadcrumbs=0,
        traces_sample_rate=0.0,
        before_send=scrub.event,  # type: ignore[arg-type]
    )
    return True
