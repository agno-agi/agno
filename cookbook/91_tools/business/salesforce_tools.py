"""Check Contact field requirements without reading any Salesforce records."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.salesforce import SalesforceTools

    salesforce = SalesforceTools(
        include_tools=["describe_object"],
        add_instructions=False,
    )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[salesforce],
        instructions="""\
Describe the Contact object. List fields with createable=true,
nillable=false and defaultedOnCreate=false. Use API names.
Report returnedFields and totalFields. Flag partial results and explain
that validation rules can add requirements beyond the field metadata.
""",
    )
    agent.print_response(
        "Which Contact fields should I prepare before an import?", stream=True
    )
