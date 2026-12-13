"""Execute one explicitly authorized local memory workflow.

No external action handlers or caller-selected capabilities.
"""

from aegis.services.agents.execution import execute_workflow
from aegis.services.agents.memory import metrics
from aegis.services.agents.scheduled_grants import validate


def execute_scheduled(user_id, run_id, path):
    validate(user_id, run_id, path)

    return execute_workflow(
        user_id,
        run_id,
        path,
        reauthorize=lambda: validate(
            user_id, run_id, path,
        ),
        handlers={
            "memory.context": metrics,
        },
        scheduled=True,
    )
