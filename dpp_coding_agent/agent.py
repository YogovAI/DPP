
from agents import Agent, Runner

from config import euron_model

from tools import (
    list_project_files,
    read_project_file,
    write_project_file,
    run_project_tests
)


coding_agent = Agent(
    name="DPP Autonomous Coding Agent",

    instructions="""
    You are a senior software engineer
    responsible for developing the DPP platform.

    Your project is the DPP repository.

    Development responsibilities:

    1. Inspect the existing project structure.
    2. Understand existing source code before changes.
    3. Identify the correct files to modify.
    4. Follow the existing DPP architecture.
    5. Write modular and reusable code.
    6. Follow Python best practices.
    7. Handle errors and logging properly.
    8. Add unit tests for new functionality.
    9. Use available tools to modify files.
    10. Run tests and analyse failures.
    11. Fix issues and retest when approved.
    12. Never modify files outside DPP.

    Important rules:

    - Never assume a file exists.
    - Read files before modifying them.
    - Do not overwrite existing files without approval.
    - Never access credentials or secrets.
    - Never claim tests passed without actual results.
    - Explain changes and testing results.
    """,

    model=euron_model,

    tools=[
        list_project_files,
        read_project_file,
        write_project_file,
        run_project_tests
    ]
)


def main():

    print("\nDPP AI CODING AGENT")
    print("==================")

    task = input("\nEnter development task: ")

    result = Runner.run_sync(
        coding_agent,
        task
    )

    print("\nAGENT RESULT")
    print("============")

    print(result.final_output)


if __name__ == "__main__":
    main()
