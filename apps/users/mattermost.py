import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10


class MattermostUnavailable(Exception):
    pass


def send_dm(username, message):
    try:
        response = requests.post(
            settings.MATTERMOST_WEBHOOK_URL,
            json={"channel": f"@{username}", "text": message},
            timeout=TIMEOUT_SECONDS,
            allow_redirects=False,
        )
    except requests.RequestException as error:
        logger.warning("Mattermost request failed: %s", type(error).__name__)
        raise MattermostUnavailable from error
    if response.status_code != 200:
        logger.warning("Mattermost request failed: status=%s", response.status_code)
        raise MattermostUnavailable
