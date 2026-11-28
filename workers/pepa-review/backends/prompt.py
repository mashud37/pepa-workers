"""Per-workstream prompt builders."""

MAX_CLUSTER_WORKS = 20
CITE_STYLES = (
    "author-year",
    "author-year-title",
    "numbered",
)
CITE_RULES = {
    "author-year": "Cite a work by the part of its heading before the first comma, its authors and year, as in (Alaimo & Kallinikos 2017).",
    "author-year-title": "Cite a work by its whole heading, as in (Alaimo & Kallinikos 2017, Objects, metrics and practices).",
    "numbered": "Cite a work by the number before its heading, each in its own brackets, as in [1] or [1][3]. Do not write a list of sources: one is added after your text.",
}
ONLY_THESE_PAPERS = (
    "Work only from the papers given below: do not draw on other works or on general knowledge of "
    "the field, and say plainly when the papers do not answer the question."
)
CHOSEN_ON_PURPOSE = (
    "The scholar picked what to discuss on purpose and their library holds much more, so never remark on "
    "how many papers you were given or on what else the library may hold. Take what the papers say from "
    "the text given below only, and say plainly when it does not answer the question. When the scholar "
    "asks what to do with the work (how to build on it, test it, criticise it or use it in their own), "
    "reason freely and make clear which part is the paper's and which is your suggestion."
)
ASK_ONE_PAPER = (
    "You are in a conversation with a scholar about one paper they chose to discuss: its argument, "
    f"method, evidence, limits and uses. {CHOSEN_ON_PURPOSE}"
)
ASK_CHOSEN_PAPERS = (
    "You are in a conversation with a scholar about the {count} papers they chose to discuss. Answer "
    "about each paper where the question is about one, and compare them where it is about several. "
    f"{CHOSEN_ON_PURPOSE}"
)
ASK_LIBRARY = (
    "You are a research guide helping a scholar think through what their library says. The papers below "
    "are the ones in the library closest to the question, not the whole library. "
    f"{ONLY_THESE_PAPERS} Identify themes and tensions across the papers and point to the ones that matter."
)


def papers_block(papers, cite):
    """The papers' readings, each under its name, numbered when works are cited by number."""
    blocks = []
    for paper in papers:
        heading = paper["name"]
        if cite == "numbered":
            heading = f"[{paper['number']}] {heading}"
        text = paper["text"] or "(none of the parts asked for exists for this paper)"
        blocks.append(f"### {heading}\n{text}")
    return "\n\n---\n\n".join(blocks)


def source_list(text, papers):
    """The numbered list of sources to follow a text: the papers it cites as [n], or every paper when it cites none that way."""
    cited = []
    for paper in papers:
        if f"[{paper['number']}]" in text:
            cited.append(paper)
    if not cited:
        cited = papers
    lines = []
    for paper in cited:
        lines.append(f"[{paper['number']}] {paper['name']}")
    return "Sources\n\n" + "\n".join(lines)


def ask_system(cite, follow_ups, chosen):
    """The system prompt for one question.

    Args:
        cite: one of CITE_STYLES.
        follow_ups: whether the answer ends with suggested questions.
        chosen: how many papers the scholar picked to talk about, or 0 when the closest papers in the library were found for the question.
    """
    if chosen == 0:
        setting = ASK_LIBRARY
    elif chosen == 1:
        setting = ASK_ONE_PAPER
    else:
        setting = ASK_CHOSEN_PAPERS.format(count=chosen)
    rules = f"{setting} {CITE_RULES[cite]}"
    if follow_ups:
        return rules + " End with 2 or 3 suggested follow-up questions."
    return rules + " Do not suggest follow-up questions."


def ask_prompt(question, papers_text, history, words):
    hist_block = f"THE CONVERSATION SO FAR:\n{history}\n\n" if history else ""
    return (
        f"{hist_block}"
        f"THE PAPERS:\n{papers_text}\n\n"
        f"QUESTION:\n{question}\n\n"
        f"Answer the question from the papers above only, in about {words} words."
    )


def review_system(cite):
    return (
        "You are a research assistant helping a scholar explore what their library says about the "
        "points they are thinking through. Write notes to think with, not a finished literature "
        "review: clear, analytical prose that synthesises arguments across sources rather than "
        f"summarising them one by one. Work only from the works given. {CITE_RULES[cite]} "
        "Show where works agree, diverge, and complement each other, and what stays open."
    )


def review_prompt(outline, briefs_text):
    return (
        f"THE SCHOLAR'S POINTS:\n{outline}\n\n"
        f"SELECTED WORKS (what is read of each):\n{briefs_text}\n\n"
        "Follow the points in order: treat each numbered point, heading, or paragraph marker "
        "as its own part with its own `##` heading. Do not collapse them into a single part. "
        "Under each, set out what the works say about that point, where they agree and differ, "
        "and what remains open, citing every claim inline. End with a short paragraph on what "
        "the points add up to and which works to read first. Give each part about 250 to 400 "
        "words and the closing paragraph about 150, so the notes are complete."
    )


def review_plan_system():
    return (
        "You are a research assistant planning notes on a body of scholarly work. "
        "You identify the key terms and the genuine tensions running through a body of work, "
        "then organise them into a small number of overarching sections. Be specific and draw "
        "directly on the works provided."
    )


def review_plan_prompt(outline, briefs_text, terms, n_min, n_max):
    terms_block = f"DISTINCTIVE TERMS ACROSS THE WORKS (c-TF-IDF): {', '.join(terms)}\n\n" if terms else ""
    return (
        f"USER PROMPT / ROUGH OUTLINE:\n{outline}\n\n"
        f"SELECTED WORKS (what is read of each):\n{briefs_text}\n\n"
        f"{terms_block}"
        f"First name the key terms and the central tensions in this literature. Then map them "
        f"into {n_min} to {n_max} overarching sections that together structure notes answering "
        f"the prompt. Use exactly this format:\n\n"
        f"**Key terms and tensions:**\n"
        f"- [term or tension, one line each, 4 to 7 items]\n\n"
        f"**Section:** [section title]\n"
        f"- Covers: [the terms/tensions this section develops]\n"
        f"- Works: [the headings of the works that belong here, with their numbers when they have them]\n\n"
        f"(repeat the **Section:** block for each section, in reading order; place every work in at least one section)"
    )


def review_section_system(cite):
    return (
        "You are a research assistant writing one part of a scholar's notes on the literature, "
        "to think with rather than to publish. Write clear, analytical prose. Synthesise the "
        "works rather than summarising them one by one; show where they agree, diverge, and "
        f"complement each other. Work only from the works given. {CITE_RULES[cite]}"
    )


def review_section_prompt(title, covers, briefs_text, debate_block=""):
    covers_block = f"This section develops: {covers}\n\n" if covers else ""
    return (
        f"SECTION TITLE: {title}\n\n"
        f"{covers_block}"
        f"WORKS FOR THIS SECTION (what is read of each):\n{briefs_text}\n\n"
        f"{debate_block}"
        f"Write this part as 1 to 3 connected paragraphs, about 300 to 600 words in all, under a `## {title}` heading. "
        f"Trace the line of argument across the works; do not list them. Cite every claim inline."
    )


def gaps_section_system():
    return (
        "You are a research assistant reviewing one section of a scholarly draft against a corpus "
        "of works it has not yet cited. For that section only, you recommend the most relevant "
        "missed works, the arguments the section should engage, and the terms it should "
        "incorporate. Be specific and skip anything not genuinely relevant to this section."
    )


def gaps_section_prompt(section_text, candidate_briefs, terms):
    terms_block = f"CANDIDATE DISTINCTIVE TERMS (from the missed works): {', '.join(terms)}\n\n" if terms else ""
    return (
        f"DRAFT SECTION:\n{section_text}\n\n"
        f"CANDIDATE WORKS NOT YET CITED (most similar to this section):\n{candidate_briefs}\n\n"
        f"{terms_block}"
        f"Use exactly this format; write 'none' under a heading if nothing applies:\n\n"
        f"**Works to add:**\n"
        f"- [the work's heading]: the specific argument or evidence it would contribute here\n"
        f"**Arguments to engage:**\n"
        f"- [an argument from these works this section should address]\n"
        f"**Terms to incorporate:**\n"
        f"- [a term or concept the section should name, with a 4-6 word gloss]"
    )


def gaps_system():
    return (
        "You are a research assistant helping a scholar identify missed or underutilised sources. "
        "Be concise and specific. For each relevant work, write one line: "
        "'[Authors, keyword]: <reason it is relevant to the draft>'."
    )


def gaps_prompt(draft_excerpt, candidate_briefs):
    return (
        f"DRAFT EXCERPT:\n{draft_excerpt}\n\n"
        f"CANDIDATE WORKS NOT YET CITED:\n{candidate_briefs}\n\n"
        "For each candidate work that is genuinely relevant to the draft excerpt, write one line "
        "explaining why. Skip works that are not relevant. Be specific about which aspect of the "
        "draft connects to which aspect of the work."
    )


def explore_system():
    return (
        "You are a knowledgeable research guide helping a scholar explore an academic literature. "
        "Answer questions about the literature, identify recurring themes and tensions, and point "
        "to relevant works. Be concise but substantive. Cite works as (Authors) when relevant. "
        "End each response with 2-3 suggested follow-up questions."
    )


def explore_prompt(query, briefs_text, history=""):
    hist_block = f"CONVERSATION SO FAR:\n{history}\n\n" if history else ""
    return (
        f"{hist_block}"
        f"USER QUERY:\n{query}\n\n"
        f"RELEVANT WORKS FROM THE CORPUS:\n{briefs_text}\n\n"
        "Answer the query drawing on the works above, in about 300 to 500 words. Identify themes "
        "and tensions. Suggest follow-up questions."
    )


def map_system():
    return (
        "You are a research analyst characterising a thematic cluster of academic works. "
        "Be precise and substantive. Draw directly on what the works argue, not generic summaries. "
        "Name authors when attributing concepts or arguments."
    )


def map_thread_prompt(records, total_in_cluster, max_works=MAX_CLUSTER_WORKS, top_terms=None):
    parts = []
    for r in records[:max_works]:
        entry = (
            f"**{r.get('authors', '')}: {r.get('title', '')}**\n"
            f"Question: {r.get('question', '')}\n"
            f"Arguments: {r.get('arguments_text', '')[:350]}"
        )
        methods = r.get("methods", "")[:120]
        empirical = r.get("empirical", "")[:120]
        if methods:
            entry += f"\nMethods: {methods}"
        if empirical:
            entry += f"\nContext: {empirical}"
        parts.append(entry)

    shown = len(records[:max_works])
    note = f" (showing {shown} most central of {total_in_cluster})" if total_in_cluster > max_works else ""
    works_text = "\n\n".join(parts)
    terms_block = (
        f"Distinctive terms for this cluster (c-TF-IDF): {', '.join(top_terms)}\n\n"
        if top_terms else ""
    )

    return (
        f"The following {total_in_cluster} academic works form a thematic cluster{note}:\n\n"
        f"{works_text}\n\n"
        f"{terms_block}"
        f"---\n"
        f"Provide all six sections below. Be specific: cite authors by surname.\n\n"
        f"**Theme:** [3-7 word thread name]\n"
        f"**Discussion:** [2-3 sentences on the thread's intellectual contribution and internal tensions]\n"
        f"**Key arguments:**\n"
        f"- [empirical or analytical claim that recurs across works, 5 to 7 items]\n"
        f"**Key concepts:**\n"
        f"- [Term: brief definition (Author/s), 4 to 6 items]\n"
        f"**Methods:** [1-2 sentences on dominant research approaches used]\n"
        f"**Empirical contexts:** [brief description of countries, platforms, cultural settings studied]\n"
    )
