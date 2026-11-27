# Privacy policy for the Sarj AI Dify plugin

Effective date: 2026-11-27. Contact: engineering@sarj.ai.

## Data processed and sent

The plugin receives the API key configured for the user's Dify provider connection and the parameters of a selected call-read tool: call/scenario/organization UUIDs, status, creation time bounds, page size, and pagination cursor. It sends these over HTTPS only to `platform-api.sarj.ai`, the fixed Sarj MCP endpoint. The API key is sent in the Authorization header, never as a URL parameter.

Sarj enforces the key's permissions and organization access. Read results can include call metadata, transcripts, analysis, and personal or sensitive conversation data. The plugin returns those results to the requesting Dify workflow. Depending on the app configuration, Dify may place them in conversation history, workflow traces, or requests to a selected model provider. Review that app's Dify and model-provider policies before enabling it.

Provider credential validation initializes MCP and reads tool metadata; it does not request call records. The plugin exposes only four call-read operations. Other operations advertised by the hosted endpoint are not exposed through this package.

## Storage, logging, and retention

The plugin does not use persistent plugin storage, create files containing user data, or send telemetry. It keeps the key, MCP session identifier, input parameters, and response in memory for the invocation, then closes the HTTP client and attempts to terminate any MCP session. It does not intentionally log credentials, parameters, results, remote error bodies, or transcripts. Fixed error messages avoid copying remote data.

Dify manages provider credentials and may retain tool inputs/results under the workspace's settings. Sarj processes API requests and call data under its own service policy. This plugin cannot delete or change records held by Dify, Sarj, or a model provider, and makes no independent retention guarantee for those services.

## Sharing and destinations

There is no plugin-operated data collection server or analytics vendor. Runtime network access is limited to the fixed Sarj HTTPS endpoint; user-supplied URLs and redirects are not supported. Distribution/dependency downloads and Dify's own runtime communications are controlled by Dify and are separate from call-read invocations.

Relevant policies: [Sarj privacy](https://sarj.ai/privacy), [Sarj terms](https://sarj.ai/terms), and [Dify privacy](https://dify.ai/privacy). An app's model-provider policy depends on the provider selected by its operator.

## Control and support

Remove or replace the credential in Dify to stop new access through that connection, and revoke an API key through your Sarj account or administrator when necessary. Contact engineering@sarj.ai for plugin privacy/security questions. Contact your Dify workspace administrator for its credential, trace, and conversation retention settings.
