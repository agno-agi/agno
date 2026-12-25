# Preview a run audit with AgentSystems Notary

From the repository root, preview the sample question and its destinations. Python 3.11 or later is enough for this step. No login, model call, signature or storage write occurs.

```bash
python cookbook/92_integrations/agentsystems_notary/record_run.py
```

## Optional publication

**Publication sends data to external services and can incur charges.** The agent sends a sample question to Claude. Notary writes the captured run summary to your S3 bucket. The signed hash, namespace and metadata go to a permanent public ledger. Keep identifying information and secrets out of the namespace. Use only a dedicated test account and content approved for these destinations.

Install the adapter in an activated environment. Follow the [Notary guide](https://docs.agno.com/integrations/governance/agentsystems-notary) to set up storage and signing. Store credentials privately and keep the signing key outside the repository.

```bash
uv pip install -U agno anthropic "agentsystems-notary[agno]==0.8.1"
```

Set `ANTHROPIC_API_KEY`, `ORG_AWS_S3_BUCKET_NAME`, `ORG_AWS_S3_ACCESS_KEY_ID`, `ORG_AWS_S3_SECRET_ACCESS_KEY`, `ORG_AWS_S3_REGION`, `ARWEAVE_PRIVATE_KEY_PATH` and `NOTARY_NAMESPACE` in the environment. The namespace is public. Choose an opaque identifier and keep a private record of its meaning.

Run this command only to publish. Repeating it can create another permanent record.

```bash
python cookbook/92_integrations/agentsystems_notary/record_run.py --publish
```

Check the S3 payload and verify its receipt separately. A model response can succeed when a storage hook fails. The destinations can be written independently. A verified receipt covers the captured summary and cannot establish completeness of the conversation.
