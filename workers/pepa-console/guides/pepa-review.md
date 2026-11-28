# pepa-review

Works with the papers pepa-sum has summarised: finds papers by meaning, maps how a field falls into
themes, answers questions about chosen papers, gathers notes on what they say about your points,
finds work a text is missing, and looks up each paper's citation details. It needs a model, and an
embedding model for the index, both chosen on **Models**.

## How it works

Every brief is turned into a vector that captures its meaning, and stored in an index. A question
about papers you pick reads those papers, every one of them, in the parts you tick: the brief, the
paragraph rundown, the quotes or the full text. Only a question to the closest papers in the
library searches the index for them. A language model then answers, writes the notes, names each theme
or explains each gap, and cites each paper by its authors and year. Every result is kept, and shows
its cost and size before it runs.

## Use it

1. **Update review index** on **Library** builds the index; run it again after new papers are
   summarised.
2. **Search**, by meaning or by a whole text of yours, lists the closest papers.
3. **Map** sorts every paper, or one list's papers, into themes, by who cites whom, or by both, and
   draws each paper as a dot. Open a theme for what it discusses, its papers and the themes beside
   it; a theme of six or more papers can be mapped in detail.
4. **Ask** works three ways. **Chat with papers** talks to papers you pick by name or from a list;
   more can be added during the chat. **Ask the literature** puts a question to the closest papers
   in the library, a list, or a theme of a map. **Work on your own text** writes notes with one
   section per point you give. Tick what is read of each paper; when it is too much for the model,
   the size line says so, and **Read only the passages closest to each question** keeps the
   passages that share the most words with it. Follow-up questions can change the papers and the
   model. **Ask** on any paper's row or page starts a chat with that paper.
5. **Look up citations** on **Library** asks only the places you tick, in the order you set: your
   Zotero library (the running app, or an export kept in **Settings › References**), the DOI printed
   in the paper, a Crossref title search, OpenAlex by DOI, OpenCitations, and a paid OpenAlex title search with its
   key. Who cites whom comes from OpenAlex and OpenCitations, where ticked. The step shows whether Zotero is connected before it runs. A service that reaches its limit
   is skipped for the rest of the run and named in the log. The Library's **Cited by** column sorts
   papers by how often they are cited. **Export references**, wherever papers are listed, writes
   BibTeX unless **Settings › References** names RIS or a formatted list in APA style.
6. **A check of your draft**, under **Ask**, lists the papers in the library a draft should engage.
