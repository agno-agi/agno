"""Rank products in a sample of paid Shopify orders."""

from datetime import date, timedelta
from os import environ

from agno.agent import Agent
from agno.tools.shopify import ShopifyTools

if __name__ == "__main__":
    shop = ShopifyTools(
        shop_name=environ["SHOPIFY_SHOP_NAME"],
        access_token=environ["SHOPIFY_ACCESS_TOKEN"],
        include_tools=["get_top_selling_products"],
    )
    since = date.today() - timedelta(days=29)

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[shop],
        instructions="""\
Request the top five products once, using the supplied start date.
Show units and original price times quantity, before discounts.
Label this as a sample of up to 250 paid orders and 100 line items per order.
Do not infer currency or claim these are store-wide totals.
""",
    )
    agent.print_response(
        f"Which products sold the most units since {since}?", stream=True
    )
