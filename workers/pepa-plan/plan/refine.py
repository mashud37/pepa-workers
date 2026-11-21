from backends import llm, prompt
from plan.labels import with_move_labels


def refine(outline, feedback, skeleton):
    revised = llm.complete(
        prompt.refine_system(),
        prompt.refine_prompt(outline, feedback),
        max_tokens=4000,
        quality=True,
    )
    return with_move_labels(revised)
