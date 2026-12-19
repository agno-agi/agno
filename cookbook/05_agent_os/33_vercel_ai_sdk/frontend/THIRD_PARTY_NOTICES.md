# AI Elements

`components/ai-elements/{message,reasoning,tool}.tsx` are adapted from
[Vercel AI Elements](https://github.com/vercel/ai-elements), retrieved from the
[official registry](https://elements.ai-sdk.dev) on 2026-12-08:

- https://elements.ai-sdk.dev/api/registry/message.json
- https://elements.ai-sdk.dev/api/registry/reasoning.json
- https://elements.ai-sdk.dev/api/registry/tool.json

The full license is [LICENSE-AI-ELEMENTS](LICENSE-AI-ELEMENTS).

Adaptations: retain only the message exports used here; use Streamdown without
optional diagram, math or syntax plugins; replace shimmer with text; limit tool
states to AI SDK v5; use a status span and preformatted payloads instead of extra
registry dependencies. Tool output also renders false, zero and null values.
Collapsible primitives are re-exported from Radix UI. Tool payloads render as
text, not HTML.

## Upstream notice

Copyright 2023 Vercel, Inc.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
