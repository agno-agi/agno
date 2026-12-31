"""Compare two GitHub triage policies without enabling either one."""

from time import time

from agno.company.declarations import AcceptanceLimits, AutoAccept

if __name__ == "__main__":
    policy = AutoAccept(
        source_ids=["agno-github"],
        executors=[],
        max_open=2,
        approve_projects=False,
    )
    trial = AutoAccept(
        source_ids=["agno-github"],
        executors=[],
        approve_projects=False,
        limits=AcceptanceLimits(
            max_acceptances=3,
            expires_at=int(time()) + 7 * 24 * 60 * 60,
        ),
    )

    print("Default executor:", policy.default_executor)
    print("Ongoing policy: finishing a Task frees a slot.")
    print(policy.model_dump_json(exclude_unset=True, indent=2))
    print("Seven-day trial: finishing a Task never restores its allowance.")
    print(trial.model_dump_json(exclude_unset=True, indent=2))
