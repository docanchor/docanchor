# Record a design decision

Decision context: the relevant part of the user's request

Read `<skill-dir>/references/contract.md`.
Read only "Decision record" in `<skill-dir>/references/templates.md`.
With Python, run the bundled script's `config --root <project> --summary`.
Otherwise read the configuration reference. Read its map section when adding the record.
Do not assume access to the parent conversation.

Require an existing handbook or project `.docanchor.json`. Otherwise suggest the Docanchor setup operation.
If the problem, options, or decision authority is missing, ask for that information.
Do not invent a meeting, date, approving person, benchmark, or rejected option.

If `schema.json` exists, `schema --root <project>` prints the sections and statuses to use.
Draft a new record in the project's existing decision folder and numbering, such as an
adopted `docs/adr/`, not in a second handbook folder. Choose an unused ID.
Include context, quality drivers, feasible options, consequences, reversal cost, and review triggers.
Default to `proposed`. Use `accepted` only with supplied authorized approval evidence.
For a reconstruction, label the evidence basis inferred and leave historical rationale unknown.
Do not rewrite historical accepted decisions. Link superseding records in both directions.
Update the decision index and document map. Check links and return the concise handoff.
