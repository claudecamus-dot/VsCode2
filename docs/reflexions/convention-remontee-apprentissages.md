# Convention: reporting a learning back to the hub

The hub **reads** project learnings; a project never writes to the hub. When something
learned here would help other projects (a measured mechanism, a trap, a rule that proved
itself or failed), drop ONE note in this repository:

- Path: `docs/reflexions/apprentissage-<subject>-<YYYY-MM-DD>.md`.
- Header, within the first 15 lines: a `# Title`, then `Origine :` (session, date, who
  asked) and `Statut :` (always « constats et propositions, à arbitrer par le hub »).
- Body: what was observed, each figure with the command that produced it (otherwise write
  « non mesuré »), then « À arbitrer côté hub » as a numbered list of proposals.
- Never include client data, secrets or personal data. Link, do not paste.

The hub's start-of-session scan detects the note (0 token, read-only, first 4 KB only) and
lists it until the hub records an arbitrage. Nothing is applied to any project without that
arbitrage. Do not copy the note into the hub yourself.

Opt out: the hub excludes a project with `"remontee_apprentissages": false` in its
`projets.json` entry (client projects not supervised by the hub are never read).
