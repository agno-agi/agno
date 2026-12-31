# SuperToken Cookbook

Run an agent powered by [SUPERTOKEN](https://supertoken.id) models. SUPERTOKEN sells prepaid AI API credits behind one OpenAI-compatible key: one-time payment, no subscription and no auto-billing. It is an API-credit service, not a crypto or NFT product.

## Usage

```python
from agno.agent import Agent
from agno.models.supertoken import SuperToken

agent = Agent(
    model=SuperToken(id="st/GLM-5.3-Flash"),
    markdown=True,
)

agent.print_response("Share a 2 sentence horror story", stream=True)
```

## Setup

Create a virtual environment and install the required dependencies:

```bash
uv venv --python 3.12
source .venv/bin/activate
```

Set your SUPERTOKEN API key as an environment variable:

```bash
export SUPERTOKEN_API_KEY=your-supertoken-key
```

Install the required packages:

```bash
uv pip install -U openai agno
```

Run the example:

```bash
python cookbook/90_models/supertoken/basic.py
```
