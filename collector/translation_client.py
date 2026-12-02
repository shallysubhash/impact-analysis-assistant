"""Google Cloud Translation Advanced NMT, separate from Drive credentials."""

import re
from pathlib import Path

from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from requests.exceptions import RequestException

from collector.drive_auth import save_token

TRANSLATION_SCOPE = "https://www.googleapis.com/auth/cloud-translation"
MAX_CHARACTERS = 5000


class TranslationError(Exception):
    """Safe provider failure without source text or response bodies."""

    def __init__(self, category: str, retryable: bool = False) -> None:
        super().__init__(category)
        self.category = category
        self.retryable = retryable


class GoogleTranslator:
    """Send only message bodies as plain text, explicitly Kannada to English."""

    def __init__(self, project: str, token_path: Path) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,61}[a-z0-9]|[0-9]+", project):
            raise ValueError("Invalid Cloud project ID")
        self.parent = f"projects/{project}/locations/global"
        self.model = f"{self.parent}/models/general/nmt"
        self.token_path = token_path
        self.credentials = Credentials.from_authorized_user_file(  # type: ignore[no-untyped-call]
            str(token_path), [TRANSLATION_SCOPE]
        )
        self.session = AuthorizedSession(self.credentials, refresh_timeout=30)  # type: ignore[no-untyped-call]

    def close(self) -> None:
        """Release network resources."""
        self.session.close()  # type: ignore[no-untyped-call]

    def translate(self, text: str) -> str:
        """Translate a bounded message; caller owns retries and persistence."""
        if not text.strip() or len(text) > MAX_CHARACTERS:
            raise TranslationError("message_size_requires_review")
        try:
            response = self.session.request(  # type: ignore[no-untyped-call]
                "POST",
                f"https://translate.googleapis.com/v3/{self.parent}:translateText",
                json={
                    "contents": [text],
                    "mimeType": "text/plain",
                    "sourceLanguageCode": "kn",
                    "targetLanguageCode": "en",
                    "model": self.model,
                },
                headers={"x-goog-user-project": self.parent.split("/")[1]},
                timeout=30,
                max_allowed_time=60,
                allow_redirects=False,
            )
        except RefreshError:
            raise TranslationError("translation_sign_in_required") from None
        except (TransportError, RequestException, TimeoutError):
            raise TranslationError("translation_network_error", True) from None
        save_token(self.token_path, self.credentials.to_json())
        status = response.status_code
        if status in (408, 429) or status >= 500:
            raise TranslationError("translation_temporarily_unavailable", True)
        if status == 401:
            raise TranslationError("translation_sign_in_required")
        if status == 403:
            raise TranslationError("translation_api_billing_or_permission_required")
        if status != 200:
            raise TranslationError("translation_request_rejected")
        try:
            translations = response.json()["translations"]
            if not isinstance(translations, list) or len(translations) != 1:
                raise ValueError
            translated = translations[0]["translatedText"]
            if not isinstance(translated, str) or not translated.strip():
                raise ValueError
        except (ValueError, KeyError, IndexError, TypeError):
            raise TranslationError("invalid_translation_response", True) from None
        return translated
