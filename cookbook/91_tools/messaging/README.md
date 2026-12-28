# Messaging

Preview outgoing messages or inspect delivery status. Run the examples from the repository root.

## Preview an action

Run locally with `agno` installed. The default command previews the action even if your keys are already set. Each optional flag can incur provider charges. Check the destination before opting in. If delivery is uncertain, check the provider’s dashboard before trying again.

```bash
python cookbook/91_tools/messaging/resend_tools.py
python cookbook/91_tools/messaging/whatsapp_tools.py
```

### [Resend](resend_tools.py)

Review the subject and HTML body in the preview. Install `openai` and `resend`, set `OPENAI_API_KEY` and `RESEND_API_KEY`, and set `RESEND_FROM_EMAIL` to an address on a [verified domain](https://resend.com/docs/send-with-python). To send a real email, append `--send EMAIL` with your own test address. The agent can trigger only the configured greeting. The toolkit reports the API result. Check delivery separately.

### [WhatsApp](whatsapp_tools.py)

Create an app with the WhatsApp product in the [Meta Apps dashboard](https://developers.facebook.com/apps/). Follow [Cloud API setup](https://developers.facebook.com/docs/whatsapp/cloud-api/get-started) to register a test recipient and set `WHATSAPP_ACCESS_TOKEN` and `WHATSAPP_PHONE_NUMBER_ID`. Set `WHATSAPP_RECIPIENT_WAID` to the recipient’s digits including country code. Set `WHATSAPP_VERSION` if your app needs a specific Graph API version.

Install `google-genai` and set `GOOGLE_API_KEY` for Gemini. Review the recipient in the preview and confirm the [approved template](https://developers.facebook.com/docs/whatsapp/cloud-api/guides/send-message-templates) `hello_world` is available in `en_US`. Append `--send` to send the template. Look for the message ID. Meta’s acceptance does not guarantee delivery.

## Connect a test account

Review permissions before connecting to a service. Examples using OpenAI need `OPENAI_API_KEY` and send tool results to the model. Model calls can incur charges.

### [Atomic Mail Workflow](atomic_mail_tools.py)

Check a workshop inbox and stop on the first failed step. The default shows how to start. Set `ATOMIC_MAIL_CREDENTIALS_DIR` to a private directory outside the repository. Add `--register your-unique-name` to provision an inbox and store its API key. Use a unique username of 5–21 characters. Registration can use substantial CPU. Run again with the same name to see the inbox reused and the count of up to five messages. Adding `--send you@example.com` also sends a real reminder. Replace the address with your own test recipient. Each step has `HumanReview(on_error="fail")` so a failed registration or read stops delivery.

```bash
uv pip install agno httpx
python cookbook/91_tools/messaging/atomic_mail_tools.py
```

### [Discord Tools](discord_tools.py)

Read a Discord channel topic without reading message history. Set `DISCORD_BOT_TOKEN` and `DISCORD_CHANNEL_ID` for a test channel the bot can view. The agent sees only `get_channel_info`. Look for the name and topic. Try a channel without a topic. The bot needs no send or delete permission.

```bash
uv pip install agno requests openai
python cookbook/91_tools/messaging/discord_tools.py
```

### [Email Tools](email_tools.py)

Preview a workshop reminder before sending it through Gmail. Run without credentials to preview the subject and body. Set `RECEIVER_EMAIL`, `SENDER_NAME`, `SENDER_EMAIL` and `GMAIL_APP_PASSWORD` to deliver through a Gmail account that supports app passwords. Review the destination and text, then add `--send` to send one real email. Change the workshop time and compare the preview.

```bash
uv pip install agno
python cookbook/91_tools/messaging/email_tools.py
```

### [Telegram](telegram_tools.py)

Check the type and title of your bot’s configured chat. Set `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID` for a demo bot and chat. The agent has only `get_chat`. Check the returned type and compare it with another test chat. Telegram may include personal details in metadata sent to the model even when the answer omits them.

```bash
uv pip install agno openai pyTelegramBotAPI
python cookbook/91_tools/messaging/telegram_tools.py
```

### [Webex](webex_tools.py)

Find group spaces visible to a Webex bot. Set `WEBEX_ACCESS_TOKEN` for a test bot already added to a space. The agent lists spaces without posting. Compare the group titles and read-only flags with what the bot can see. Change the prompt and instructions to show only read-only group spaces.

```bash
uv pip install agno openai webexpythonsdk
python cookbook/91_tools/messaging/webex_tools.py
```

## Preview a tool before using a service

Run the script from the repository root in an activated environment. Without
a flag it prints help. The flagged commands use `OPENAI_API_KEY` and can incur
charges. See also the [temporary Morph edit](../models/README.md#review-a-morph-edit).

### Preview an SES newsletter

Install `agno openai boto3 httpx`. [Review the proposed email](aws_ses_tools.py)
before the tool executes. The script fetches up to three public Hacker News
stories and sends their titles and links to OpenAI. It stops at the Agno
confirmation step and prints the draft. No SES send permission is needed.
Use a clean development environment since Boto3 can read local AWS configuration.

```bash
python cookbook/91_tools/messaging/aws_ses_tools.py --preview
```

## Read from a test account

Use test accounts with read permissions. Provider calls can incur charges. For the agent examples, install `openai` and set `OPENAI_API_KEY` as well. Those examples send the tool results to the model, which can include workspace or repository data.

| Example | Mode | Additional package | Settings | What to try |
| --- | --- | --- | --- | --- |
| [List public Slack channels](slack_tools.py) | Agent | `"agno[slack]"` | `SLACK_TOKEN` | Use a test workspace and a bot with `channels:read`. The example does not read message history or post a message. |
| [Check carrier details](plivo_tools.py) | Direct | `plivo` | `PLIVO_AUTH_ID`, `PLIVO_AUTH_TOKEN`, `PLIVO_LOOKUP_NUMBER` | Set `PLIVO_LOOKUP_NUMBER` to your own number in E.164 format. A lookup can incur charges and Plivo can log the number. |
| [Count message statuses](twilio_tools.py) | Direct | `twilio` | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | The lookup reads message records locally. Only status counts are printed. No phone number or message text is sent to a model. |
