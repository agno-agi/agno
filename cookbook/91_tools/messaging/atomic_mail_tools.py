"""Register or reuse an Atomic Mail inbox, check it and optionally send one message."""

from argparse import ArgumentParser
from os import environ

from agno.tools.atomic_mail import AtomicMailTools
from agno.workflow.step import Step, StepInput, StepOutput
from agno.workflow.types import HumanReview
from agno.workflow.workflow import Workflow


def inbox_workflow(username: str, recipient: str | None) -> Workflow:
    mail = AtomicMailTools(credentials_dir=environ["ATOMIC_MAIL_CREDENTIALS_DIR"])

    def register(step_input: StepInput) -> StepOutput:
        result = mail.register_inbox(username)
        if "error" in result:
            return StepOutput(error=result["error"], success=False)
        action = "Reused" if result["idempotent"] else "Registered"
        return StepOutput(content=f"{action} {result['inbox']}")

    def read(step_input: StepInput) -> StepOutput:
        result = mail.list_inbox(limit=5)
        if "error" in result:
            return StepOutput(error=result["error"], success=False)
        return StepOutput(content=f"Fetched {result['count']} recent messages.")

    def send(step_input: StepInput) -> StepOutput:
        if not recipient:
            return StepOutput(content="No recipient selected. Skipped delivery.")
        result = mail.send_email(
            to=recipient,
            subject="Workshop reminder",
            body="Please bring your laptop to the workshop on Friday at 10 am.",
        )
        if "error" in result:
            return StepOutput(error=result["error"], success=False)
        return StepOutput(content=f"Sent {result['email_id']} to {recipient}.")

    return Workflow(
        name="Check a workshop inbox",
        steps=[
            Step(
                name="Register",
                executor=register,
                human_review=HumanReview(on_error="fail"),
            ),
            Step(name="Read", executor=read, human_review=HumanReview(on_error="fail")),
            Step(name="Send", executor=send, human_review=HumanReview(on_error="fail")),
        ],
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--register", metavar="USERNAME", help="Create or reuse an inbox"
    )
    parser.add_argument("--send", metavar="EMAIL", help="Send one real reminder")
    args = parser.parse_args()
    if not args.register:
        if args.send:
            parser.error("--send requires --register")
        print(
            "Use --register USERNAME to create or reuse an inbox and check recent mail."
        )
    elif not environ.get("ATOMIC_MAIL_CREDENTIALS_DIR"):
        parser.error(
            "Set ATOMIC_MAIL_CREDENTIALS_DIR to a private directory for this inbox."
        )
    else:
        workflow = inbox_workflow(args.register, args.send)
        result = workflow.run(input="Check the workshop inbox.")
        for step in result.step_results:
            if isinstance(step, StepOutput):
                print(f"{step.step_name}: {step.content}")
