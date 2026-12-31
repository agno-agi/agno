# Search cloud files

Each script reads remote content, sends it to OpenAI for embeddings and prints short excerpts from the best matches. Use sample data you can share with OpenAI. Cloud access and embeddings may incur charges. The Qdrant index lives in memory for one run. S3 downloads use a temporary working directory.

Install the local Agno checkout, `openai`, `qdrant-client` and the packages for the source you want. Set `OPENAI_API_KEY`. For PDFs also install `pypdf`. Use read-only credentials and absolute paths for credential files.

| Example | Additional packages and configuration |
| --- | --- |
| [S3](aws_s3.py) | `boto3`, AWS credentials, `AWS_S3_BUCKET` and optionally `AWS_REGION` |
| [Azure Blob](azure_blob.py) | `azure-storage-blob`, `azure-identity`, `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_CONTAINER_NAME`, `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` |
| [Azure Blob with SAS](azure_sas.py) | `azure-storage-blob`, `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_CONTAINER_NAME`, `AZURE_SAS_TOKEN` containing the query string without the leading question mark |
| [Google Cloud Storage](google_cloud_storage.py) | `google-cloud-storage`, Application Default Credentials, `GCS_BUCKET_NAME` and optionally `GCP_PROJECT` |
| [SharePoint](sharepoint_files.py) | `msal`, `SHAREPOINT_HOSTNAME`, optionally `SHAREPOINT_SITE_PATH` such as `sites/finance`, and the same tenant, client and secret variables as Azure Blob |
| [Dynamic GitHub repositories](github_repository.py) | Two public repositories, no token required |
| [GitHub and S3](multi_source.py) | Same setup as S3 and one object key |

Run the public GitHub example from the repository root. The results label each README excerpt with its repository.

```bash
python cookbook/11_knowledge/05_integrations/cloud/github_repository.py
```

For storage providers, replace the path with one small file relative to the bucket, container or default drive. Pass `--query` to change the question.

```bash
python cookbook/11_knowledge/05_integrations/cloud/aws_s3.py reports/update.pdf --query "What were sales in May?"
python cookbook/11_knowledge/05_integrations/cloud/multi_source.py guides/setup.md
```

The S3, Azure Blob, Google Cloud Storage and SharePoint scripts also accept `--folder reports`. This can embed every readable file under that path. Check the path first. SharePoint resolves folders automatically and Azure checks for a matching folder when it cannot find a blob, even for a file request. Use a dedicated test location or credentials limited to a single object when you need to restrict access.
