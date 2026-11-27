from collections.abc import Generator
from typing import Any

from dify_plugin import Tool
from dify_plugin.entities.tool import ToolInvokeMessage

from sarj.client import SarjMCPClient
from sarj.inputs import SarjError, validate_inputs


class SarjReadTool(Tool):
    backend_tool: str = ""

    def _invoke(self, tool_parameters: dict[str, Any]) -> Generator[ToolInvokeMessage]:
        try:
            arguments = validate_inputs(self.backend_tool, tool_parameters)
            with SarjMCPClient(self.runtime.credentials.get("api_key")) as client:
                result = client.call_read(self.backend_tool, arguments)
        except SarjError as error:
            raise ValueError(str(error)) from None
        yield self.create_json_message(result)
