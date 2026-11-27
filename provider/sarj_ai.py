from typing import Any

from dify_plugin import ToolProvider
from dify_plugin.errors.tool import ToolProviderCredentialValidationError

from sarj.client import SarjMCPClient
from sarj.inputs import SarjError


class SarjAIProvider(ToolProvider):
    def _validate_credentials(self, credentials: dict[str, Any]) -> None:
        try:
            with SarjMCPClient(credentials.get("api_key")) as client:
                client.check_credentials()
        except SarjError as error:
            raise ToolProviderCredentialValidationError(str(error)) from None
