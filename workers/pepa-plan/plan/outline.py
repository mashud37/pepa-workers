import config
from backends import llm, prompt
from plan.labels import with_move_labels


def generate(idea, literature, skeleton, structure=None, blueprint=None):
    outline = llm.complete(
        prompt.outline_system(),
        prompt.outline_prompt(idea, literature, skeleton, structure, blueprint),
        max_tokens=config.MAX_TOKENS_OUTLINE,
        quality=True,
    )
    return with_move_labels(outline)
