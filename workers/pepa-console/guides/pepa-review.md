# pepa-review

Works with the papers pepa-sum has summarised: finds papers by meaning, maps how a field falls into
themes, answers questions about chosen papers, gathers notes on what they say about your points,
finds work a text is missing, and looks up each paper's citation details. It needs a model, and an
embedding model for the index, both chosen on **Models**.

## How it works

Every brief is turned into a vector that captures its meaning, and stored in an index. A question
about papers you name reads those papers, every one of them, in the parts you tick: the brief, the
paragraph rundown, the quotes or the full text. Only a question about the whole library searches
the index for the closest papers. A language model then answers, writes the notes, names each theme
or explains each gap, and cites each paper by its authors and year. Every result is kept, and shows
its cost and size before it runs.

## Use it

1. **Update review index** on **Library** builds the index; run it again after new papers are
   summarised.
2. **Explore › Search**, by meaning or by a whole text of yours, lists the closest papers.
3. **Explore › Map** sorts every paper, or one list's papers, into themes, by who cites whom, or by
   both. Open a theme for what it discusses, its papers and the themes beside it; a theme of six or
   more papers can be mapped in detail.
4. **Explore › Ask** answers about one paper, the ticked papers, a list or the whole library. Tick
   what is read of each paper; when it is too much for the model, the size line says so, and
   **Read only the passages closest to each question** keeps the passages that share the most words
   with it. **Answer as notes** writes one section per point you give. Follow-up questions can
   change the papers and the model. **Ask about this paper** on a paper's page does the same for
   that paper.
5. **Look up citations** on **Library** asks only the places you tick, in the order you set: your
   Zotero library (the running app, or an export kept in **Settings › References**), the DOI printed
   in the paper, a Crossref title search, OpenAlex by DOI, OpenCitations, and a paid OpenAlex title search with its
   key. Who cites whom comes from OpenAlex and OpenCitations, where ticked. The step shows whether Zotero is connected before it runs. A service that reaches its limit
   is skipped for the rest of the run and named in the log. The Library's **Cited by** column sorts
   papers by how often they are cited.
6. **Develop › Check a text** lists the papers in the library a text should engage.
