# AI Elements

`components/ai-elements/{message,reasoning,tool}.tsx` are adapted from
[Vercel AI Elements](https://github.com/vercel/ai-elements), retrieved from the
[official registry](https://elements.ai-sdk.dev) on 2026-12-08:

- https://elements.ai-sdk.dev/api/registry/message.json
- https://elements.ai-sdk.dev/api/registry/reasoning.json
- https://elements.ai-sdk.dev/api/registry/tool.json

Copyright 2023 Vercel, Inc. Licensed under Apache-2.0. The upstream notice is
reproduced in LICENSE-AI-ELEMENTS-NOTICE; the full license is LICENSE-AI-ELEMENTS.

Adaptations: retain only the message exports used here; use Streamdown without
optional diagram, math or syntax plugins; replace shimmer with text; limit tool
states to AI SDK v5; use a status span and preformatted payloads instead of extra
registry dependencies. Tool output also renders false, zero and null values.
Collapsible primitives are re-exported from Radix UI. Tool payloads render as
text, not HTML.
