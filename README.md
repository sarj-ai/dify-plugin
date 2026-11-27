# Sarj AI for Dify

Read call history, transcripts, and post-call analysis from your connected [Sarj AI](https://sarj.ai) organization.

<img src="_assets/icon.png" alt="Sarj AI" width="96" />

This plugin exposes four read tools. The hosted MCP endpoint advertises eight tools, including separately scoped call-management writes; this package does not expose those writes and does not make the entire endpoint read-only.

## Requirements and setup

1. Use an existing Sarj organization account and create or obtain **your own API key with `calls:read` permission**. Organization and role permissions still apply. Ask your organization administrator or engineering@sarj.ai if you cannot obtain an authorized key.
2. Install the reviewed Marketplace plugin, or upload its `.difypkg` to your Dify workspace when testing a candidate. Local package installation may require your Dify administrator's signature policy.
3. In the Sarj AI provider credential form, enter the raw API key into **Sarj API key**. Do not include `Bearer`, paste it into a prompt, or put it in a tool parameter. Dify manages the credential; the plugin sends it only to Sarj over HTTPS.
4. Add the required read tools to your Dify workflow or agent. Start with **List Calls** and use a returned call UUID in the other tools.

The plugin targets Python 3.12, Dify 1.16.0 or later, and the pinned Dify Plugin SDK in `requirements.txt`. It requires outbound HTTPS to **platform-api.sarj.ai:443**. There is no OAuth sign-in inside this plugin; it authenticates with the key supplied by each Dify provider connection.

## Tools

| Dify tool | Sarj MCP method | Inputs |
| --- | --- | --- |
| List Calls (`list_calls`) | `listCalls` | Optional scenario UUID, exact status, creation time bounds, page size, cursor, and organization UUID |
| Get Call (`get_call`) | `getCall` | Call UUID |
| Get Call Transcript (`get_call_transcript`) | `getCallTranscript` | Call UUID |
| Get Call Analysis (`get_call_analysis`) | `getCallAnalysis` | Call UUID |

List Calls returns the newest calls first. Page size must be an integer from 1 to 100; the default is 20. Pass the returned `next_cursor` to read another page. Date filters must be ISO 8601 datetimes with a timezone: `created_from` is inclusive and `created_to` is exclusive. Leave organization UUID blank for normal use; selecting another organization requires an authorized Sarj super-admin key and is still checked by Sarj.

Example workflow: List Calls with status `completed` and page size `5`, select one returned `id`, then Get Call Transcript or Get Call Analysis. Ask the agent to preserve missing or pending values. Transcript and analysis availability depends on call completion, processing, and organization features.

The plugin returns the server's structured JSON, or its text content when structured content is unavailable. It does not invent a transcript, analysis, or outcome.

## Privacy and failure behavior

Call records and transcripts can contain personal or sensitive conversation data. Select only records your workflow is authorized to process and configure the Dify app's retention and model-provider settings appropriately. See [PRIVACY.md](PRIVACY.md) for the data flow and retention boundary.

The plugin uses a fixed MCP endpoint, four-method allowlist, input validation, a 30-second request budget, a two-MiB response limit, and best-effort MCP session termination with a separate two-second cleanup limit. It follows no HTTP redirects and performs no automatic retries. Credential validation reads the tool catalog, not call records.

Authentication, permission, rate-limit, timeout, and protocol failures use fixed messages. Remote error bodies, credentials, and call content are not included in those errors or logged by this plugin. If a response exceeds the size limit, narrow the request or retrieve fewer calls.

## Support, source, and license

- Source repository: https://github.com/sarj-ai/dify-plugin
- Support and security reports: **engineering@sarj.ai**
- [Sarj setup documentation](https://github.com/sarj-ai/mcp-integrations)
- [Sarj privacy policy](https://sarj.ai/privacy) and [service terms](https://sarj.ai/terms)

The plugin source is MIT-licensed; Sarj names and logos remain brand assets. The license does not cover Sarj's hosted service implementation or grant trademark rights. The plugin is free to install; Sarj account/API access and any Dify/model usage charges are separate.

## Development and verification

Install Python 3.12 and uv, create `.venv`, then run:

```sh
uv venv --python 3.12
uv pip install --python .venv/bin/python -r requirements.txt -r requirements-dev.txt
make check
make package DIFY_CLI=/path/to/dify PACKAGE_OUTPUT=/path/to/sarj_ai-0.1.0.difypkg
```

Tests use synthetic HTTP responses and sample UUIDs only. They never connect to Sarj or use a live credential. A real Dify Cloud/Community Edition install and an authorized account smoke test are separate publication gates; a package-validation pass alone is not evidence that those gates were completed.
