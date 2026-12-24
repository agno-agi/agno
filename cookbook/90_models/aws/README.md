# Amazon Bedrock

Choose the API you want to use.

- [Bedrock Converse](bedrock/) uses `AwsBedrock` with the AWS SDK. Try a single prompt or pass in an open async client.
- [Claude on Bedrock](claude/) uses `Claude` from `agno.models.aws` with the Anthropic Bedrock client.
- For an Anthropic API key, use the [direct Claude examples](../anthropic/).

Activate your Python environment and run the examples from the repository root.
Both Bedrock clients need a region and AWS credentials authorized to invoke the chosen model or inference profile. Set `AWS_REGION`, `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`. For temporary credentials also set `AWS_SESSION_TOKEN`. Keep credentials out of your code. Check model and region access before running a script. Model and tool requests can incur charges.

If you already use an AWS profile, you can supply `session=boto3.Session(profile_name="your-profile")` to either model. For an SSO profile, sign in with the AWS CLI first.

To try [retries](retry.py), install `boto3` and pass a Bedrock model ID available to you.

```bash
python cookbook/90_models/aws/retry.py amazon.nova-pro-v1:0
```

Use `--no-retries` to disable additional attempts by Agno.
