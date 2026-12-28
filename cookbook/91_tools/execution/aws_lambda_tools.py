"""List one page of AWS Lambda function names without invoking any function."""

from argparse import ArgumentParser
from contextlib import closing

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    from agno.tools.aws_lambda import AWSLambdaTools

    functions = AWSLambdaTools(region_name=args.region, enable_invoke_function=False)
    with closing(functions.client):
        page = functions.list_functions()
    if page.startswith("Error"):
        raise RuntimeError(
            "Could not list functions. Check your region and IAM permissions."
        )
    print("Region:", args.region)
    print("No functions returned." if page.endswith(": ") else page)
