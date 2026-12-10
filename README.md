# Nexus Portraits

A local tool that makes stylized portraits of New Thought teachers for the New Thought Nexus library. It runs on the owner's AI workstation and is driven from the nexus-ai app.

For each teacher on the owner's list, the tool:

1. finds up to three public-domain or openly licensed photographs that certainly show them, from a few open collections with reliable rights records (Wikidata with Wikimedia Commons, the Library of Congress, Wellcome Collection; see `brain/spec/sources.md`);
2. turns each into portraits in the owner's halftone style (white dots on transparency, and black and white; 1,000 and 500 px);
3. checks the results, with local models first and the cloud only as a fallback;
4. keeps each portrait with its original and rights record, and writes it as a delivery package that the workstation ships to the library.

An admin approves each portrait in the library's own queue, and the tool picks up the library's decisions by asking for them. Nothing the tool makes goes live by itself.

Claude builds it card by card, the way it builds Library-AI Rev1.

**Status:** planning. There is no code yet.

- Agents (Claude, Codex, Gemini, reviewers): start at [CLAUDE.md](CLAUDE.md).
- People: start at [brain/README.md](brain/README.md).
