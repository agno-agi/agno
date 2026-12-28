# Business services

Look up a brand, customer, product or support ticket. Run the examples from the repository root.

## Connect a test account

Review permissions before connecting to a service. Examples using OpenAI need `OPENAI_API_KEY` and send tool results to the model. Model calls can incur charges.

### [Salesforce](salesforce_tools.py)

Inspect Contact field requirements without querying customer records. Set `SALESFORCE_USERNAME`, `SALESFORCE_PASSWORD` and `SALESFORCE_SECURITY_TOKEN` for a test org. Set `SALESFORCE_DOMAIN` to `test` for sandbox login. If SOAP login is disabled, pass `instance_url` and `session_id` from an authorized session to the constructor. The agent can only describe schema. Check how many fields were returned out of the total. The default cap is 100. Try another object or raise `max_fields` if the answer is partial. Field flags alone cannot capture all validation rules.

```bash
uv pip install agno openai simple-salesforce
python cookbook/91_tools/business/salesforce_tools.py
```

### [Shopify](shopify_tools.py)

Rank products by units in a sample of paid orders. Set `SHOPIFY_SHOP_NAME` to the store subdomain and `SHOPIFY_ACCESS_TOKEN` to a test shop token with `read_orders` and `read_products` access. Use the access token, never the app secret. The tool samples up to 250 paid orders and 100 line items per order, skipping variants without a product. Its value is original unit price times quantity, before discounts. Compare units over a shorter window by changing 29 to 6. Treat these figures as a sample.

```bash
uv pip install agno openai httpx
python cookbook/91_tools/business/shopify_tools.py
```

## Read support tickets

Pick one row and run its script from the repository root. Each example gives the model one read tool. Use a test account with access only to data you can share. A tool filter limits operations. The provider credentials determine which records the tool can access.

Install `agno openai` and set `OPENAI_API_KEY`. Add the packages and environment variables in the table. Live runs send prompts and results to the model provider and can incur charges. Keep credentials in your environment and out of prompts.

| Example | Additional packages | Environment | What to try |
| --- | --- | --- | --- |
| [Zendesk](zendesk_tools.py) | `requests` | `ZENDESK_COMPANY_NAME`, `ZENDESK_USERNAME`, `ZENDESK_PASSWORD` | Search Help Center article bodies. Use the subdomain alone, `you@example.com/token` as the username and an API token in the password variable. OAuth-only accounts need a different client. |

Run from the repository root.

```bash
python cookbook/91_tools/business/zendesk_tools.py
```

## Read from a test account

Use test accounts with read permissions. Provider calls can incur charges. For the agent examples, install `openai` and set `OPENAI_API_KEY` as well. Those examples send the tool results to the model, which can include workspace or repository data.

| Example | Mode | Additional package | Settings | What to try |
| --- | --- | --- | --- | --- |
| [Look up a brand](brandfetch_tools.py) | Agent | `httpx` | `BRANDFETCH_API_KEY` | Use `--search` with `BRANDFETCH_CLIENT_ID` to search by name. The default domain lookup uses `BRANDFETCH_API_KEY`. |
