# Decisions

These are settled by the owner. Each entry gives the date, the source and the requirements it touches. Newest decisions go at the bottom, and an entry is never edited: when a decision changes, add a new entry and mark the old one *superseded by D-nn*.

## From the briefs

**D-01 · 2026-10-17 · A standalone tool, and the harness's first test** · B1
The portraits tool is built separately from Library-AI, as its own app in its own repo, and it is the first project the autonomous build harness runs end to end (Library-AI readiness gate G10).

**D-02 · 2026-10-19 · No dependency on the library** · B2 · *supersedes B1's API hand-off* · *input and output superseded by D-22/D-45 (the authors list) and D-31/D-37/D-42 (hosted, with an API); "no dependency on the library" stands (SCOPE-02)*
The tool's input is the owner's `teachers.csv`. Its output is a shared Drive folder. It no longer reads teachers or requests from the library's API, and no longer posts portraits to it. The library reads the folder later. → SCOPE-02, IN-01, OUT-01

**D-03 · 2026-10-17 · Sources and rights** · B1, B2 · *sources widened by D-21 and D-46; the rules stand*
- Originals come from Wikimedia Commons and the Library of Congress only.
- Public domain comes first (public domain, CC0, "no known restrictions"), then CC BY and CC BY-SA. Nothing else, ever.
- Only certain matches count, by three rules in order: the Wikidata image (P18), Commons depicts (P180), and Library of Congress name with dates.
- A full record is kept for every original.

→ SRC-01..10

**D-04 · 2026-10-17 · The style is the owner's and fixed** · B1, B2 · *amended by D-18 (the AI blend), D-39 (the other versions) and D-49 (code outline)*
- A one-colour halftone, made by code: round white dots on a 45° grid, about 110 across, with dark tones transparent.
- One thin, smooth white outline.
- A head-and-shoulders square crop with no background.
- The likeness is never made by an image model.
- One recipe for every teacher, recorded with each portrait.
- A 1,000 × 1,000 PNG, white on transparency.

→ STY-01..07

**D-05 · 2026-10-17 · Starting models** · B1, B2 · *cut-out provider superseded by D-19; outline models superseded by D-49 (code outline); checker by D-52*
- The outline starts with Gemini 3 Pro Image, with GPT Image 2 and FLUX.2 Pro as challengers.
- The draft check uses a vision model from a different family than the outline model.
- The cut-out uses Bria RMBG 2.0 or the like, with a direct fal key if OpenRouter has none.

→ PIP-03, PIP-07, PIP-09

**D-06 · 2026-10-17 · Spending** · B1, B2 · *numbers superseded by D-54*
- The tool has its own OpenRouter key.
- The cap for the first run is $250. The estimates are about 17 cents per attempt, $100 to $200 for the first run over a few hundred teachers, and about $30 for the trial.
- The tool stops at the cap and logs spend per attempt.

→ RUN-04, TRI-07

**D-07 · 2026-10-17 · The trial sits inside the first run, and nothing waits for the owner** · B1, B2 · *contenders superseded by D-49 and D-56 (the three enhance models)*
- The trial uses the owner's three originals plus about 20 found originals (screened prints, a tiny original, a group photo, an engraving, a damaged print).
- The three outline models are compared, and the best one wins (the cheaper one when they're close).
- A board goes to the owner for a veto.

→ TRI-01..08

**D-08 · 2026-10-17 · Failure policy** · B1, B2 · *limits superseded by D-40 and D-51 (6 drafted, 12 pre-checked per teacher per run; three slots)*
- Two failures set an original aside.
- A turn-down in the library sets it aside at once.
- At most three originals per teacher.
- After that, the teacher keeps the blank portrait until new candidates appear on a later run.

→ PIP-11

## From the owner, in planning

**D-09 · 2026-10-17 · Testing standard** · owner, stated for Library-AI and applied here
"I just need to make sure the features work reasonably well without bugs." There is no scientific evaluation, and the testing scheme stays simple. → build-plan §Testing, CLAUDE.md rule 6

**D-10 · 2026-10-19 · Where the planning lives** · owner
All planning and notes for this project live in this repo (LibraryAI-Portraits). Library-AI---Rev1 is read-only for Claude. → CLAUDE.md rule 3

**D-11 · 2026-10-19 · Planned for the harness, reviewed by other agents first** · owner
The plan is structured so the autonomous build harness can build from it. Other AI tools review the plan before any building starts. → plan/, reviews/

## Context: the owner's standing decisions about the harness

These were settled for the harness project rather than this repo. They are recorded here because this project is the harness's first run and the plan must fit them.

**D-12 · 2026-10 · How the harness works** · owner · *partly superseded by D-65 (who codes and checks, the digest, where it runs) and D-62 (merging)*
- A conductor script guides the build.
- Opus makes the judgment calls and tries to solve stuck features before parking them.
- Claude, OpenAI Codex and Gemini code and check each other's work. An "A" grade means every check passes across several models.
- One feature at a time, with reliability over speed: it's fine to run for days within subscription usage limits.
- No required human checkpoints: the owner gets a digest they can veto, plus notifications and a way to send feedback and new directions from their phone.
- It runs locally on the owner's Windows PC, in WSL, using subscription usage rather than API pricing.

→ plan/build-plan.md §Working with the harness, Q-17

## From the owner, in planning (continued)

**D-13 · 2026-10-19 · The examples are for evaluating the processing only** · owner · *resolves Q-10*
- The source of the three example originals in `design/portraits/` is unknown. The owner supplied them so Claude can work out and test the processing steps.
- They are style targets and test inputs only, and are **never delivered** as portraits.
- Charles Fillmore, Emilie Cady and Ernest Holmes go through normal sourcing like every other teacher.

→ IN-09, TRI-02

**D-14 · 2026-10-19 · The tool keeps everything needed to credit each portrait** · owner
"When you build the portraits tool, you will need to track relevant metadata so we can credit appropriately in the library."
- Every delivered portrait carries the full rights and credit record of its original.
- A record that can't support a proper credit is never delivered.

→ SRC-08, SRC-11, OUT-02, OUT-04

**D-15 · 2026-10-19 · The harness is designed in a separate chat** · owner · *resolves Q-17*
- The owner designs the build harness in another chat.
- This repo's interface to it is the feature-card format in `plan/features.md` and "Working with the harness" in `plan/build-plan.md` §4. Both stay provisional until the harness design fixes its input format.

→ CLAUDE.md, plan/

**D-16 · 2026-10-19 · Prototype the style before the build** · owner · *resolves Q-04*
The owner supplied the examples "so you can evaluate the steps you need to process the image". Claude prototypes the processing steps against them in Phase 0 (P0-3), before the harness builds anything.

→ STY-07, F-16

**D-17 · 2026-10-19 · Descreen book prints with an edge-preserving blur** · owner
"Two of my portraits, Fillmore and Cady, come from books and already have a dot pattern... You need to apply a filter with an edge preserving blur before applying the new halftone texture."
Every original gets an edge-preserving blur before the halftone, stronger with a notch filter when a printed screen is found. → PIP-05, F-13

**D-18 · 2026-10-19 · Adopt the AI-enhanced blend, with safeguards** · owner · *resolves Q-21; amends STY-04*
"So many of the ones we have are bad quality, and applying the halftone filter reduces the quality further. Using a 50% blend with the safeguards you suggest adds detail back into the image, while staying close to the original portrait."
The safeguards are:
- a light-touch prompt;
- align before blending, and refuse the copy if it won't align;
- a 50% blend share, kept as a setting;
- the likeness checked against the original;
- everything recorded;
- the trial compares with and without the blend.

→ PIP-13, STY-04, F-30

**D-19 · 2026-10-19 · All AI through OpenRouter, one key** · owner · *resolves Q-18 (provider)*
"I want the AI accessible from open router so I only have to enter one key."
Every model call (pre-check, enhance, cut-out, draft check, outline contenders) goes through OpenRouter, and there is no fal key. OpenRouter has no dedicated background-removal model, so the cut-out comes from an image-editing model's keyed background (PIP-03). → PIP-03, IN-11, RUN-04, architecture

**D-20 · 2026-10-19 · Claude proposes the prompts** · owner · *resolves Q-22*
The owner's in-between files from months ago no longer exist, and the owner asked Claude to suggest the tools and prompts. The proposals are in `prototype/prompts/` and are tested in the trial. → PIP-02, PIP-03, PIP-09, PIP-13

**D-21 · 2026-10-19 · Look beyond Commons and LoC, with rights tracked** · owner · *widens D-03*
"You will have to suggest sources we can pull the files from automatically. I know about wikimedia commons, but there are others. You will also need to pull the metadata and rights etc with these files, and keep track of them."
Claude proposes the sources, their match rules and the rights evidence in `spec/sources.md`; the owner picks which to adopt (Q-23). Every original considered is kept in a permanent rights log. → SRC-01, SRC-03, SRC-12, SRC-13, AC-06

**D-22 · 2026-10-19 · The teacher list comes from the pipeline's authors list** · owner
The owner pointed to `collection/authors.csv` in library-pipeline ("an authors list ... I am pulling books for the library project"), which Claude reads read-only. The portraits tool takes its teachers from it, so there is one list. The sync and enrichment method is proposed (IN-12, IN-13). → IN-01, IN-12, IN-13, contracts/teachers-csv.md

**D-23 · 2026-10-19 · The edge-preserving blur stays** · owner
"Still do the edge preserving blurring you already committed on the original image etc to prevent weird artifacts from the halftone filter."
It is kept on every original, as in D-17. *Proposed* (C): the AI copy gets the same blur before blending. → PIP-05, PIP-13

## The owner's new requirements (2026-10-19, 11:53)

**D-24 · 2026-10-19 · No portraits extracted from books** · owner · *withdraws rule R4 and SRC-13*
"Omit the Internet archive please. It's too much of a hassle to fetch and extract images from books unless it's absolutely necessary."
- The Internet Archive and book plates are dropped, and so are plates in LoC or Wellcome digitised books.
- This can be reopened only if coverage proves it's absolutely necessary.

→ SRC-03, SRC-13, F-33, Q-24

**D-25 · 2026-10-19 · Up to three different portraits per teacher** · owner
"Find and collect / process / categorize multiple different portraits of each teacher if they are available. For popular teachers like Charles Fillmore, we may have up to 3 different portraits."
- The tool must check, visually, that the portraits it keeps are actually different.
- What counts as different, and how it's checked, is tracker topics T-03 and T-16.

→ T-03, T-04, T-16

**D-26 · 2026-10-19 · Three versions of every portrait** · owner
1. The original file.
2. The processed version as designed so far: white halftone dots on transparency, with the white outline.
3. **A black-and-white halftone cropped to the outline:** black and white inside the outline, transparent outside.

The exact definitions are tracker topics T-02 and T-15.

**D-27 · 2026-10-19 · Portraits organised by teacher** · owner
"The app we are building will need to organize these portraits for us by teacher after processing." → T-06

**D-28 · 2026-10-19 · An API for the library** · owner
"We will also need to build API integration so the library can integrate with this tool, and pull the records."
This replaces or extends the file hand-off of B2. Where it runs and what it offers are tracker topics T-01, T-08 and T-09.

**D-29 · 2026-10-19 · Plan the other picture sources, detail them later** · owner · *answers part of Q-23*
"Build a plan to incorporate the other repositories you suggest for picture sources. For now, track that we need to do it. When we get to a formal planning review we will go over what is required in detail."
- Sources to plan: Wikidata/Commons, the Library of Congress, Wellcome Collection, Smithsonian Open Access, NYPL Digital Collections and DPLA (leads).
- The Internet Archive is omitted (D-24).
- The details are tracker topic T-11.

**D-30 · 2026-10-19 · Plan in dependency order, with a tracker** · owner
"Build a detailed plan for all the things we need to review and plan to make this app. We should be making those decisions first that later ones may depend on. Create a tracker that logs everything and tracks it as we go."
`brain/tracker.md` is the planning tracker. Topics are taken in its order.

## T-01: where the app runs (2026-10-19, 12:26)

**D-31 · 2026-10-19 · Fully hosted, with a two-way API** · owner · *T-01*
"Fully hosted yes."
- Processing, the API, the worker, the schedule, the database and file storage all run on a host, not on the owner's PC. The harness still builds on the owner's PC.
- The API serves records and files to the library, and takes the library's approvals and requests back ("you can build the API as you suggest").
- Supersedes the PC-run, Drive-delivered design of B2 (RUN-01, OUT-01..OUT-10, SCOPE-02).

**D-32 · 2026-10-19 · The authors list comes through GitHub** · owner
"Integration with GitHub is best for the authors list." "You can add GitHub integration to the scope."
The hosted app reads `collection/authors.csv` from the private library-pipeline repo through the GitHub API, with a read-only token limited to that repo. → IN-12, T-10, T-21

**D-33 · 2026-10-19 · An admin page to browse** · owner
"Yes, I want an admin page interface to browse."
The app has admin pages for browsing portraits by teacher; what else they show is decided at T-06. → T-06

**D-34 · 2026-10-19 · Extra keys are fine when needed; keep complexity low** · owner · *resolves Q-25*
"I am not opposed to adding other API keys as needed, just trying to keep the complexity to a minimum."
All AI still goes through OpenRouter (D-19). Other services (GitHub, data sources, the host) may have their own keys where needed, kept to a minimum.

**D-35 · 2026-10-19 · The owner can deploy by hand** · owner · *T-27* · *Replit superseded by D-36, and Railway by D-70: the owner's own path is Northflank's dashboard, in a browser (it has no phone app)*
"I am also not opposed to having to deploy myself from Replit. I can access it from my phone if necessary, and the harness is going to keep me updated remotely."
A deploy may be a one-tap step by the owner, announced in the harness digest. Deploys without clicking are a nice-to-have, not a requirement for choosing the host.

## From the library's planning (relayed by the owner, 2026-10-19, 18:10)

**D-36 · 2026-10-19 · Host: Railway** · owner · *closes T-01* · ***superseded by D-70 (2026-10-23): the host is Northflank***
"Take the host decision to Railway and skip the Replit spike; brain/reference/hosting-railway-review.md in Rev1 is written for both projects."
- The app is hosted on Railway. No Replit spike is run.
- Rev1's `brain/reference/hosting-railway-review.md` applies to both projects. It is copied here unchanged, with its commit, once it reaches GitHub.
- The harness's throwaway test (`handoffs/harness-throwaway-test.md`) stays the harness's own test, now on Railway for certain.

→ T-01, T-23, T-27

**D-37 · 2026-10-19 · The library adopts this project's API** · owner (library planning) · *settles T-09's direction*
"The library has adopted its D-28/D-31 API design and the three-portrait scope; the library expects to pull, to send decisions back, and to adopt its OpenAPI file."
- This project defines the API and publishes an OpenAPI file. The library adopts it, pulls records and files, and sends its decisions back.
- The library's earlier plan (a Drive door, and one manifest per run with one portrait per teacher) is replaced on its side.

→ T-08, T-09, OUT-*, Q-09

**D-38 · 2026-10-19 · Approval and the main portrait are decided in the library** · owner (library planning) · *closes T-05*
"Its T-05 (approval, main portrait) is answered on the library's side: approval happens in the library's queue and is reported back."
- Every portrait waits in the library's approval queue. The library reports each decision back to the tool through the API: approved, turned down, chosen as the teacher's main portrait, and requests such as Try again.
- The tool proposes; the library decides.

→ T-05, T-08, T-19, IN-06, IN-07

**D-39 · 2026-10-19 · The versions of a portrait, exactly** · owner · *closes T-02*
Answers to T-02's choices (mock-ups in `prototype/out/versions-board.png`):
1. **Original:** the file is kept exactly as downloaded. Its viewing copy for the admin page and previews is a **PNG**, not a JPEG: "make it PNG please to preserve transparency."
2. **White version:** "1000 px large, and 500px small versions."
3. **Black-and-white version:** **option C, black edge.** The gap and the line are black, so the figure sits on a thin black margin. It is clipped at the line's outer edge, which gives the same footprint as the white version. Same crop as the white version, at 1,000 px and 500 px.
4. **AI working files:** the AI-enhanced copy and the cut-out mask are kept **and offered to the library** through the API.

Claude's proposals carried with this decision (not objected to; the layout is confirmed at T-06):
- the version names;
- the portrait ids `<teacher_id>-<n>`, never reused;
- the viewing copy at most 1,600 px on the long side, never enlarged.

→ T-02, T-06, T-08, T-13, T-15, STY-08, STY-09, OUT-05, OUT-11

**D-40 · 2026-10-19 · Portraits per teacher, and what counts as different** · owner · *closes T-03*
1. **Different means a different photograph:** another sitting, age or pose. Other scans, crops, retouches or prints of the same photograph are **copies**. Only the best copy is kept; the others are logged as copies.
2. **Choosing three when there are more:** the teacher's best-known image (Wikidata's main image, P18) comes first, if it passes. Then come the best-quality photographs, spread across the teacher's life.
3. **A better copy of an approved portrait** is offered to the library as a new draft, marked as a better copy. The approved one stays until the library swaps them.
4. **A turned-down photograph comes back only as a clearly better copy.**

Claude's proposals carried with this decision (marked *proposed* in PIP-14..PIP-17):
- the cap of 3 is a setting (`max_portraits_per_teacher`);
- what counts as "clearly better";
- a turn-down whose reason is "not this teacher" or "don't use this photograph" never comes back.

→ T-03, T-04, T-16, T-19, T-20, PIP-11, PIP-14..PIP-17, SRC-07

**D-41 · 2026-10-19 · No category scheme; the library may correct what's recorded** · owner · *closes T-04*
- Asked which labels each portrait should carry, the owner said: "This kind of detail isn't important for my needs." So there is **no category scheme**: no pose, medium or quality labels for their own sake.
- What D-25 meant by "categorize" is covered by organising the portraits by teacher (D-27).
- A portrait records only what the tool needs anyway:
  - its source (SRC-08);
  - whether it is the best-known image (PIP-16);
  - an **approximate date**, used to spread the three across the teacher's life (PIP-16, D-40). It comes from the source's date, or else from the pre-check's age estimate plus the birth year.
- **Set automatically; the library can correct it.** A correction sent back through the API replaces the tool's value and is never overwritten by a later run.

→ T-04, T-07, T-08, PIP-16, PIP-18

**D-42 · 2026-10-19 · Storage, history, backups and the admin page** · owner · *closes T-06*
1. **Where files live:** in the tool's own bucket on Railway *(since D-70: Cloudflare R2)*. There is no Google Drive copy. The owner: "Library makes a local copy of all portraits it pulls through the api." So the library keeps its own copy of every portrait it pulls. The API must make that easy (T-08): a listing of what changed since a date, with each file's checksum.
2. **History:** the files of a replaced or turned-down portrait are kept as history, and its status is marked.
3. **Backups:** the database only, at first (Railway's Postgres backups; *since D-70, Northflank's*). The bucket can be rebuilt from the rights log. Only the AI copies would cost again, and the library holds its own copies of everything it pulled.
4. **Admin page:** browse and run status, read-only. It shows:
   - portraits by teacher, with all versions, credits and the library's decisions;
   - runs, spend and errors.

   Approvals stay in the library (D-38).

Claude's proposals carried with this decision (not objected to):
- the layout `portraits/<teacher_id>/<portrait_id>/` with the eight files of OUT-11 and a `record.json`, the database being the source of truth;
- candidates that never become a portrait are logged in the rights log, not stored.

→ T-06, T-08, T-19, T-21, T-23, OUT-01, OUT-09, OUT-12, OUT-13

**D-43 · 2026-10-19 · The records, as proposed** · owner · *closes T-07*
The owner reviewed the T-07 proposal (`topics/T-07-records.md`), raised nothing, and moved on to the next step ("Please guide me to the next planning step"). So the proposal stands:
- teacher, candidate (the rights log), portrait, file, library decision, request, run and spend records, and each portrait's history;
- stable ids;
- turn-down reasons;
- library decisions applied once even if sent twice;
- no personal details of the library's admins.

→ T-07, T-08, T-13, T-19

**D-44 · 2026-10-19 · The library API: one key, pull only, requests at once** · owner · *closes T-08*
1. **One key** for the library, for reading and for sending decisions and requests. The owner can switch it off or replace it at any time.
2. **The library checks on its own schedule.** It reads the change feed; the tool never calls the library, and holds no library key.
3. **Requests are handled right away.** The worker picks them up within minutes, and the result shows in the change feed.

Claude's technical choices carried with this decision (OpenAPI draft 1, `contracts/portraits-api.openapi.json`):
- conventions copied from the library's own API;
- resending a decision or request is safe;
- signed 15-minute file links;
- additive changes within v1.

→ T-08, T-09, T-19, T-21, IN-06, IN-07, OUT-14

**D-45 · 2026-10-19 · The teacher list** · owner · *closes T-10; resolves Q-01, Q-26*
1. **Active authors only** (182 today), the same rule as the pipeline. A proposed author gets portraits once the owner makes them active in `authors.csv`.
2. **Missing life dates and Wikidata ids are filled automatically only when two sources agree:** Wikidata and the Library of Congress name authority (id.loc.gov). The rest are listed for the owner with the evidence, as a CSV of suggested additions for `authors.csv`. The tool never writes to library-pipeline.
3. **A teacher with no Wikidata id and no dates after that is skipped** and listed on the admin page. They get no portrait until the owner adds an id or dates to `authors.csv`.

Claude's choices carried with this decision:
- **Teachers and their stable ids live in the app's database.** There is no `data/teachers.csv` in the repo; Q-14 is superseded by D-31.
- **Date forms:** the `authors.csv` forms are read (`YYYY-YYYY`, `d. YYYY`, `b. YYYY`, blank). Any other form is treated as unknown and reported. This resolves Q-12.
- **Clashing ids:** a clashing slug gets a `-2` suffix and is reported. There are no duplicate names today. This resolves Q-13.

→ T-10, T-12, IN-12, IN-13, SRC-06, Q-01, Q-12, Q-13, Q-14, Q-26

**D-46 · 2026-10-19 · Picture sources for the first build** · owner · *closes T-11*
After the formal review (`topics/T-11-picture-sources.md`):
1. **First build: the three keyless sources.**
   - Wikidata with Wikimedia Commons;
   - the Library of Congress (Prints & Photographs);
   - Wellcome Collection;
   - plus the LoC name authority, which identifies teachers (D-45).

   No new keys.
2. **Smithsonian Open Access only if the coverage survey shows gaps.** It needs a free api.data.gov key.
3. **NYPL is dropped.** Its API was retired on 1 August 2026.
4. **DPLA is not used at all.** One less key and one less thing to build.

Claude's proposals carried with this decision:
- a coverage survey early in the build: a live run that searches, downloads nothing and spends nothing on AI;
- polite clients:
  - an identifying User-Agent, which Wikimedia's 2026 limits require;
  - pacing to each source's published limits (the LoC: 20 searches a minute);
  - backing off on 429 or a CAPTCHA page.

→ T-11, T-12, T-13, T-22, SRC-01, SRC-09, SRC-14, sources.md

**D-47 · 2026-10-19 · Match rules settled; any medium, the trial decides** · owner · *closes T-12; resolves Q-11*
- **Engravings, drawings and paintings** are accepted when they pass the pre-check, with the medium recorded. If engravings halftone badly in the trial, one setting (`allowed_media`) turns them off.

Claude's refinements carried with this decision:
- **R3 by catalogue id.** When a LoC or Wellcome record carries the person's LoC name id, and that id is the teacher's (found under D-45), the id alone is the match. Otherwise the name-and-dates rule applies (SRC-05).
- **Pasted links** (`try_link`) may point to any adopted source: Commons, the LoC or Wellcome.
- **SRC-06** follows D-45. A missing Wikidata id is accepted only when Wikidata and the LoC name authority agree; otherwise the teacher is skipped and listed.

→ T-12, SRC-03..SRC-06, PIP-02, Q-11

**D-48 · 2026-10-19 · Licences and credits** · owner · *closes T-13; resolves Q-16*
1. **Stylized portraits made from public-domain or CC0 originals are released as CC0** (public domain dedication). This matches the ministry's mission, and it sidesteps whether a code-made halftone can be copyrighted at all.
2. **Credit lines name New Thought Nexus as the maker:** "Portrait by New Thought Nexus, adapted from: <original credit>".

Claude's rules carried with this decision (`SRC-11`; background, not legal advice):
- The original and its viewing copy keep the original's own licence and credit.
- The adaptations (white and black-and-white versions, the AI copy, the mask) follow the original:
  - **public domain, CC0 or "no known restrictions" → CC0;**
  - **CC BY → CC BY 4.0**, crediting the original's author and licence, marked "adapted from";
  - **CC BY-SA → CC BY-SA 4.0.** ShareAlike requires it; 4.0 is allowed as a later version for 2.0 and up. Anything older is held for the owner.
- Each file records its licence, licence link and credit line.

→ T-13, SRC-11, OUT-11, OUT-14, Q-16

**D-49 · 2026-10-19 · The recipe is the starting point; the outline is drawn by code** · owner · *closes T-14; resolves Q-05*
1. **The board is close enough to build on.** Recipe 0.4.0 (`prototype/recipe.py`, its settings and `prototype/out/`) is the starting point the build reproduces (F-16). The trial may still tune it, under a new `recipe_version` (STY-05).
2. **The outline is drawn by code only,** from the cut-out. It is free and identical every run, and the prototype matches the owner's line (6 px, 2 px out). The image-model outline and its contenders are dropped from the method and from the trial.

Claude's proposal carried with this decision: **cut-out sanity limits** (PIP-19), from the examples' measurements. A draft breaking any of them is refused before the check.

→ T-14, T-22, STY-07, PIP-07, PIP-19, TRI-03, F-20, Q-05

**D-50 · 2026-10-19 · Telling photographs apart; when unsure, the same photograph** · owner · *closes T-16*
- **When even the vision model can't tell** whether two pictures are the same photograph, the tool treats them as the same, and keeps only the better copy.

Claude's method carried with this decision (PIP-20; prototype `prototype/same_photo.py`):
1. **A quick fingerprint** of the cropped face catches exact and near-exact duplicates.
2. **Feature matching:** SIFT points, a ratio test, and RANSAC on a similarity transform, also tried mirrored. At least 40 consistent points means the same photograph; 20 or fewer means different.
   - In the prototype, 30 doctored copies of the three originals scored 56–330: crops, rescans, reprints, blurred, darker, noisy and mirrored.
   - Different photographs scored at most 19.
3. **Between 20 and 40, the vision model decides.** If it is unsure too, they are the same photograph.

Every new candidate is compared with the teacher's other candidates and with all their portraits, turned-down ones included (PIP-17).
- The thresholds are confirmed on real pairs before the build relies on them: two sittings of the same teacher, collected by the coverage survey (SRC-14).

→ T-16, PIP-15, PIP-17, PIP-20, SRC-14

**D-51 · 2026-10-19 · Checks and failures** · owner · *closes T-17; resolves Q-06, Q-07*
1. **One remake with a fresh AI copy.** With the outline drawn by code, the AI-enhanced copy is the only step that can come out differently. A failed draft is remade once with a new copy. A second failure sets the original aside, and the next candidate is tried.
2. **The black-and-white version gets no AI check of its own.** It is made from the same layers as the checked white version, so code checks it (STY-08, STY-09).

Claude's proposals carried with this decision:
- The AI draft check (PIP-09) runs once per draft, on `white-1000`.
- A failure a new AI copy can't change sets the original aside at once: the crop, or a cut-out limit when there was no AI copy.
- Per teacher, per run: at most 6 originals reach drafting (two tries for each of three slots), and at most 12 are pre-checked. Pre-check failures don't count toward the 6.
- Turn-downs arrive through the API (D-44), not `status.json`.

→ T-17, PIP-09..PIP-12, Q-06, Q-07

**D-52 · 2026-10-19 · Checking models** · owner · *closes T-18*
- **Claude Haiku 5.5 for the pre-checks** (`anthropic/claude-haiku-5.5`), the many cheap calls.
- **Claude Sonnet 5.5 for the draft check and the same-photograph tie-break** (`anthropic/claude-sonnet-5.5`), where judgement matters.
- All are called through OpenRouter (D-19). They are a different family from the image models (Google, OpenAI), so the family rule holds.

OpenRouter prices on 2026-10-19:
- Haiku 5.5: $0.10 per million input tokens, $0.50 output;
- Sonnet 5.5: $2 in, $10 out.

`doctor` confirms the ids and prices at build time.

Claude's prompts carried with this decision:
- `same_photo.md` v1 (PIP-20);
- `precheck.md` v2, which adds the age estimate for PIP-18 and drops book plates;
- `outline.md` withdrawn (D-49).

The image model is unchanged: Nano Banana Pro, with Nano Banana 2 and GPT Image 2 as the trial's challengers.

→ T-18, PIP-02, PIP-09, PIP-20

**D-53 · 2026-10-19 · How runs work** · owner · *closes T-19; resolves Q-02, Q-08*
1. **Nightly, with requests at once.**
   - A nightly cron job syncs the teacher list and queues teachers with open slots.
   - The worker works through the queue.
   - The library's requests are queued as they arrive (D-44).
2. **Sources are searched again monthly** for teachers with open slots, so new uploads are picked up within a month.
3. **How the owner hears about it:**
   - the library's daily admin email mentions new portraits waiting (a request to the library's planning);
   - the tool's own errors, spend and runs are on its admin page (OUT-13);
   - Railway alerts on crashes and failed deploys *(since D-70, Northflank's notifications; the harness's alerts on the control issue cover the build)*.

   There is no email of the tool's own, and no extra key.
4. **A Try-again note guides a fresh AI copy.**
   - The note goes to the enhance prompt and to the draft check.
   - A note about the crop or the outline can't change one portrait under one recipe (STY-05). The tool answers that it can't, and suggests `another_original`.

Claude's choices carried with this decision:
- a database-backed queue, so a redeploy or crash resumes without paying twice (RUN-03);
- teachers whose three slots are full (approved or waiting) are skipped. The tool knows what's waiting from its own records and the library's decisions (this resolves Q-02);
- run reports live on the admin page.

→ T-19, RUN-01, RUN-02, RUN-08, RUN-09, IN-06, Q-02, Q-08

**D-54 · 2026-10-20 · Spending caps** · owner · *closes T-20; replaces D-06's numbers*
1. **The first full run is capped at $100.** The estimate is $40–80. At the cap the run stops cleanly and carries on the next night.
2. **After that: $30 a month and $10 a night.**
3. **The trial's budget is $30.** The estimate is $5–10, since the trial now compares only the three image models on about ten originals.

Claude's estimate (2026-10-19 prices, AI only; hosting about $8–15 a month on top):
- about $0.17 per portrait, or up to about $0.35 with a remake:
  - an AI copy about $0.14;
  - a Sonnet check about $0.02;
  - Haiku pre-checks a fraction of a cent each;
- then a few dollars in a normal month.

Claude's proposals carried with this decision:
- a per-teacher cap of $2 per run;
- **the owner sets a credit limit on the OpenRouter key itself** as a backstop (owner input O-4).

→ T-20, RUN-04, TRI-07

**D-55 · 2026-10-20 · Security** · owner · *closes T-21*
1. **The admin page uses one password.** It is long, kept in the owner's password manager, stored only as a hash, and gives a 30-day session on the phone. Login attempts are rate-limited.
2. **The same OpenRouter key is used in every environment.**

Claude's choices carried with this decision (RUN-10):
- **Transport and files:** HTTPS only. The bucket is private; files go out through 15-minute signed links.
- **The library's key:** random, at least 32 bytes, stored as a hash, made and switched off by a command, and shown once (D-44).
- **Secrets:** Railway variables per environment *(since D-70, Northflank secret groups)*, never in the repo, logs or API answers. A test scans for them.
- **Rate limits** on the API and the login.
- **Outbound calls** only to the adopted sources and OpenRouter (SRC-01).
- **Environment caps:** since the key is shared, staging gets its own low caps ($2 a night and $10 a month), and spend is recorded with the environment's name. Pull-request copies make no paid calls at all: they run in stub mode (RUN-10), and since D-67 they don't get the key. The key's credit limit (O-4) is the backstop across them all. *(Corrected 2026-10-21: this line had given pull-request copies "$2 a night", against RUN-10.)*

→ T-21, RUN-10, IN-11, OUT-13, OUT-14

**D-56 · 2026-10-20 · The trial** · owner · *closes T-22; resolves Q-19*
1. **The checker's scores pick the winning image model, and the owner can veto** (as B2). The run doesn't wait for the owner.
2. **The board also shows each portrait without the AI blend** (the same layers at 0%), so the owner can see what the blend adds. It costs nothing.

Claude's proposals carried with this decision:
- **The trial set:**
  - the owner's three originals, test only (D-13);
  - about 20 originals picked from the coverage survey (SRC-14): dot-screened book prints, a tiny original, a group photo, an engraving and a damaged print;
  - teachers with several photographs, including copies of one photograph and two sittings of one teacher. These set PIP-20's thresholds on real pairs.
- **The contenders** are the three enhance models: Nano Banana Pro, Nano Banana 2 and GPT Image 2.
- **"Close"** means a total score within 5% of the best; the cheaper model then wins.
- **The board** goes on the admin page, and the harness digest links to it for the veto. There is no Drive copy (D-42). *(Since D-63, the link and the veto are on the control issue.)*
- **Engravings** are turned off by the owner's veto if they look bad on the board (D-47).
- **Cost:** about $11 of the $30 budget (D-54).

→ T-22, TRI-02..TRI-06, PIP-20, Q-19

**D-57 · 2026-10-20 · TypeScript, like the library** · owner · *closes T-23; resolves Q-15*
- Asked whether to build in Python (where the image work is native and the prototype already is) or in TypeScript like Library-AI, **the owner chose TypeScript**. The harness then rehearses the library's exact toolchain.
- **The cost:** the image steps are ported from the Python prototype to OpenCV.js (WebAssembly) and `sharp`. A porting spike comes first, and fallbacks are planned for each known gap.
- The Python prototype stays as the reference implementation. The TypeScript port must reproduce its outputs within tolerances (F-16).

Claude's architecture carried with this decision (`spec/architecture.md` v2, proposed):
- Node 24 LTS, Express, zod, Drizzle with SQL migrations, Postgres and a Postgres-backed queue;
- the Railway bucket through the S3 SDK *(since D-70, Cloudflare R2, still through the S3 SDK)*;
- `sharp` and OpenCV.js; YuNet for faces;
- server-rendered admin pages;
- `node:test`;
- Railway configured as code (`.railway/railway.ts`) *(since D-70, Northflank templates in the repo)*.

→ T-23, T-24, T-25, RUN-01, RUN-05, RUN-06, F-16, Q-15

## After the consistency pass (2026-10-20)

**D-58 · 2026-10-20 · The bulk-upload zip is dropped; B2's checks restated for the API** · owner · *resolves Q-27*
"To question 27 - yes drop the bulk upload."
- **OUT-08 (the zip) is withdrawn.** The library pulls everything through the API.
- The "yes" is taken as accepting Q-27's proposal as a whole:
  - OUT-10's acceptance check becomes the library pulling from a seeded staging copy and sending one decision of each kind;
  - AC-01..AC-03 are the restated versions in requirements §9.

→ OUT-08, OUT-10, AC-01..AC-03, F-05

**D-59 · 2026-10-20 · Full teachers are searched monthly too; the first-run cap is a total for the first pass** · owner · *resolves Q-28*
"To question 28 - yes."
1. **Teachers whose three slots are full are searched again monthly too,** but only for clearly better copies and higher-ranked photographs (PIP-17). It's a setting (`researchFullTeachers`, on). This reconciles D-40 with D-53.
2. **"$100 for the first full run" (D-54)** is a total for the first pass over the list, from the release until the queue first empties, across the nights it takes.
   - The $10 night cap doesn't apply during it.
   - If $100 is reached, the rest of the pass carries on from the next night under the regular caps.
   - The pass's spend doesn't count toward a month.

→ RUN-02, RUN-04, RUN-08, PIP-17, F-17, F-25, F-47

## From the first outside review (Argon, 2026-10-20)

**D-60 · 2026-10-20 · Optional id columns in the authors list** · owner · *from argon-5*
- The tool reads two optional columns in library-pipeline's `collection/authors.csv`: `wikidata_qid` and `lcnaf_id`.
- The owner adds the ids the tool suggests (IN-13) there; dates go in the existing `dates` column.
- Claude checked that this is safe for library-pipeline: it reads `authors.csv` by column name and rewrites it keeping every existing column (`pipeline/collection.py`, `pipeline/propose.py`).

→ IN-01, IN-02, IN-12, IN-13, F-02, F-31

**D-61 · 2026-10-20 · A full teacher can be offered a higher-ranked different photograph** · owner · *from argon-13; confirms D-59*
- When a teacher's three slots are full and a clearly higher-ranked **different** photograph turns up (for example their best-known image), it is offered with `replaces` set to the portrait it would displace. The library decides.
- So `replaced` now means **"superseded by the portrait in `replaced_by`"**: a better copy or a higher-ranked photograph the library approved in its place, or a newer draft that replaced a waiting one.

→ PIP-16, PIP-17, OUT-07, IN-07, the API contract, F-48

## From the harness chat (relayed in `Coding Harness Instructions.md`, harness plan `68dee18`, 2026-10-20)

The owner made these in the Coding Harness chat; the IDs in brackets are that chat's.

**D-62 · 2026-10-20 · Merge right away** · owner · *HD-44*
"Merge the cards right away, yes."
- A card merges as soon as its blocking checks pass, with its evidence posted on the control issue (D-63) at once.
- The morning digest is only a summary. The owner's veto still reverts a merge.
- This replaces "merges when its blocking checks pass and the digest has gone out".

→ `plan/build-plan.md` §4, HT-05, HT-27

**D-63 · 2026-10-20 · Phone control through GitHub: the control issue** · owner · *HD-42, HR-57*
- Each project's repo gets one GitHub issue, the **control issue**. The owner steers by replying there, from the GitHub app or by email reply:
  - `/status`, `/pause` (after the current step), `/stop` (now), `/resume`;
  - `/approve <id>`, `/veto <id>`;
  - `/direct <plain words>`, which the Tech Lead reads but which can't raise a budget or a permission.
- The harness reads the issue every 2 minutes and takes commands only from the owner's GitHub account. ntfy push alerts notify at once and link to the issue.
- **Never idle waiting for the owner:** a question goes out as an alert at once, and the harness carries on with every card the question doesn't block.
- **Authorizations the owner keeps** are asked on the control issue with an instant alert, naming the exact action and why: email to a real address other than the owner's, a production deploy or switch-on, deleting production data, spend above a cap, new keys or accounts, anything irreversible outside the repo.
- Wherever this project's notes said "the digest" as a gate or a channel, they now mean the control issue.

→ `plan/build-plan.md` §4, CLAUDE.md, TRI-05, HT-05, HT-08, HT-22, HT-27, HT-28

**D-64 · 2026-10-20 · The harness's use of the PC and the plans** · owner · *HD-40, HD-41*
- **No usage reserve** (HD-41): the harness uses each subscription until the tool stops it, including extra usage the owner turns on, then waits for the reset.
- **The PC is dedicated to the build while it runs** (HD-40): library-pipeline doesn't run on it then. If it's needed during a build, the owner runs it on a second PC (HD-49).

→ `plan/build-plan.md` §4

**D-65 · 2026-10-20 · How the harness builds this project** · owner, through the harness chat (HD-47 placed its instructions here) · *supersedes parts of D-12*
- **Only Claude (Opus 5.5) writes the product's code.** Gemini lists the cases each card's tests must cover; Codex writes the card's acceptance tests first, and they're locked; Codex and Gemini review each commit independently; a verifier from another family adds tests at each phase's gate card; the Tech Lead (Opus, maximum effort) rules from a fixed menu, and logs each ruling.
- **An A grade** is computed by the conductor, never awarded by a model: every blocking check, both reviews and the smoke checks pass, for one commit.
- **The digest they can veto** becomes the control issue (D-63).
- **It runs in a worker box on the owner's PC:** a Docker container holding only the card's working copy, the agents' logins and the test services, with no GitHub or host credentials. Only the conductor pushes, merges and deploys, and it never runs project code with `railway run`.
- **A build agent** reads what its packet names, changes only its card's `Owns`, never edits the notes, and writes `BLOCKED.md` when a spec or test looks wrong.
- The cards follow the harness's **format 1**, and the project gets a `harness.yaml`.
- **Added 2026-10-22** (the harness's instructions as of HD-59, after its own reviews):
  - on size L cards, the **contract comes before the tests**, and the tests are written from it;
  - each card's tests run **by file path, printing TAP** (`./node_modules/.bin/tsx --test --test-reporter=tap "test/fNN-*.test.ts"`), never by a name filter or with `npx`. Each test case has a unique name starting with its card's ID, and the harness checks that every named case ran and passed;
  - **each card says what it creates** (module paths and exported names, or the routes and commands), so the tests and the code meet;
  - a card merges by a **fast-forward push** to `main`. If `main` moved meanwhile (a planning push, say), the card brings it in and is checked again;
  - **deploys and health checks start at one named card** (`deploy.starts_at`: F-36 here), so earlier scaffolding never triggers a rollback;
  - **pull-request copies are based on staging, never production,** and the health check names its environment, database and bucket.

→ CLAUDE.md, AGENTS.md, GEMINI.md, `harness.yaml`, `plan/build-plan.md` §4–5, `plan/features.md`

## From the owner, on the harness's instructions (2026-10-21)

**D-66 · 2026-10-21 · A 24-hour veto window for production** · owner · *the harness chat matched it on 2026-10-22 (HD-59: "Switch to 24 hours for the portraits", replacing its earlier 72)*
"24 hours."
- A production deploy, or switching something on there, waits 24 hours after its notice on the control issue, so the owner can `/veto` it.
- The window covers one exact release, and restarts if the release changes. The conductor promotes only after the notice is posted, and only if it read the control issue within the last 10 minutes.
- Production's first deploy is the release (F-47), and it goes through the window like any other. (The trial moved to staging the same day, because no check may touch production.)

→ `harness.yaml` (`deploy.production`), `plan/build-plan.md` §4

**D-67 · 2026-10-21 · Keep one OpenRouter key** · owner · *confirms D-55; the same as HD-50 in the harness chat ("Lets use the one paid key for portraits")*
"Keep one key."
- One key serves production and staging. The per-environment caps in code are the first line, and normally stop spending. The key's limit at OpenRouter is the hard ceiling the provider enforces, since code the builder can edit isn't a boundary.
- **Pull-request copies don't get the key at all,** so they can't spend even if their code is wrong (Claude's choice; it keeps one key).
- **The key's limit is set in steps** by the owner (O-4), never higher than what the plan can spend by then (Claude's proposal):
  1. from the first live card to the release: **$50**, no reset (staging's $10 a month while building, the trial's $30, and a margin);
  2. at the release (F-47): raised by the first pass's **$100**;
  3. after the first pass: switched to **$40 a month** (production's $30 and staging's $10).

→ O-4, RUN-04, RUN-10, `plan/build-plan.md` §3 and the release checklist

**D-68 · 2026-10-21 · The admin site gets a front page** · owner
"Yes, include them."
- **A front page** says whether all is well: last night's run, the month's spend against its cap, errors, and a short list of what needs the owner (teachers to identify, held originals, anything stuck).
- **Portraits are shown on the library's dark page colour,** since the white versions are invisible on white.
- **The trial board** lays each original's results side by side, so the owner's veto of the trial's choice is easy to make.
- Everything else stays plain: server-rendered pages, one stylesheet, nothing to design.

→ OUT-13, TRI-05, F-46

**D-69 · 2026-10-21 · Per-card spending caps are soft** · owner, in the harness chat (HD-56)
- The harness adds up spend after each check and stops a card once it's over its cap. A card's own `Side effects: paid (≤ $N)` sets that cap, overriding the default `per_card_usd`.
- The key's limit at OpenRouter stays the hard ceiling (D-67).
- Here, live checks start the app's own jobs over the web (RUN-11), so the harness reads the spend from `GET /api/ops/spend` after each check.

→ `harness.yaml` (`limits`), RUN-04, RUN-11, F-27, F-52, F-29

## From the harness chat: the host (2026-10-23)

**D-70 · 2026-10-23 · Host: Northflank, not Railway** · owner, in the harness chat (HD-60) · *supersedes D-36*
- **Why:** on 2026-10-21 Railway disclosed that attackers may have read customers' environment variables. The owner moved hosting to Northflank for every project the harness builds.
- **Two Northflank projects:**
  - **staging and the pull-request copies** share one. The harness's everyday token reaches only this project;
  - **production** has its own. Only the harness's conductor holds a production token, and uses it only to promote after the veto window (D-66). The owner can promote by hand in Northflank's dashboard (D-35).
- **Pull-request copies** are Northflank preview environments, made from a preview template for each pull request. Each has its own database and test secrets. They're deleted when the pull request closes or merges, or after the lifetime the template sets.
- **Staging** deploys on each merge to `main`.
- **Health checks** are the service's readiness and liveness checks. **Migrations** run as a job step in each release, and stay additive.
- **No hard spending cap at Northflank,** only a billing threshold. So copies get a short lifetime, and the harness's daily clean-up removes leftovers.
- **Files:** Cloudflare R2 or Northflank's MinIO add-on. Postgres add-ons have pgvector built in. There's no phone app; the owner uses the dashboard in the phone's browser.
- As before, the harness reaches deployed copies over HTTP only, never through the host's command line or a shell in a container.

Claude's choices carried with this decision (proposed; `spec/architecture.md`):
- **Files in Cloudflare R2,** not MinIO. It's cheaper (10 GB free, then $0.015 per GB-month, with no egress fees), durable without a volume to look after, and the owner already uses R2 for the library's backups. There are three buckets, production, staging and previews, each with its own token that can reach only that bucket. Each pull-request copy works under its own prefix in the previews bucket, which empties itself after 7 days.
- *(Superseded by D-72: no templates; the owner sets the layout up with the harness chat.)* **Northflank templates in the repo** (`northflank/staging.json`, `preview.json`, `production.json`), applied one way, from the repo, so a dashboard change never lands on `main` by itself. They describe the two projects, the pipelines, the release flows and the preview template, and hold no secret values. **The production project stays empty until the release:** its template is run then, by the conductor (D-71: the release notice names it, so the veto covers it), so nothing in production exists, let alone runs on a schedule, before F-47.
- **Pull-request copies start with an empty database,** migrated (since D-72: at start-up), with the test credentials seeded at start-up (fixture portraits only through a `seed_fixtures` job), rather than a copy of staging's. Nothing real ever reaches a test copy.
- **The preview secret group has its own test credentials,** not staging's, so a pull request's code can't use staging's ops key to start paid jobs there.
- *(Superseded by D-72: production deploys staging's shared build.)* **Production builds the promoted commit itself.** A Northflank pipeline can't span two projects, so production's release flow, started after the window, backs up the database, runs the migrations and deploys that exact commit.
- **The owner's own commands** (making the library's key, setting the admin password) run in a shell on the web service, from Northflank's dashboard. The harness never does this.
- **If any key was ever stored in Railway, it's rotated.** The portraits app had no Railway project yet, but the throwaway test or another project may have.
- **The environment is named by the app's own variable,** `PORTRAITS_ENV` (`production`, `staging` or `preview`), set in each secret group. A missing or unknown value stops start-up.
- **Liveness is its own route,** `GET /api/v1/live`, which checks only that the process is up. `/api/v1/health` is the readiness check, so a database outage takes a copy out of service without making Northflank restart it in a loop (contract draft 8).
- **Pull-request copies live at most 3 days** *(6 hours since D-72)* (the preview template's lifetime), and none has the AI key: the preview secret group doesn't hold it.
- **Cost:** about $25 a month for production (web, worker, Postgres, the nightly job), and about as much again for staging while it runs. The owner can pause staging between builds. Railway was estimated at $8–15 a month, since it bills only what's used; Northflank bills each running instance by the hour. R2 stays within its free tier.

→ RUN-01, RUN-05, RUN-07, RUN-09, RUN-10, RUN-11, RUN-12, IN-11, OUT-12, SRC-01, TRI-06, architecture, the contract (draft 8), `harness.yaml`, F-36, F-37, F-49, F-51, F-17, F-50, O-1, O-4, O-8..O-11, O-13, O-14, the build plan's §4 and §6, the release checklist, HT-02..HT-33, T-01

## From the harness chat: its answers and the card check (2026-10-23, later)

**D-71 · 2026-10-23 · The harness chat's answers to our twelve questions (HD-65)** · harness chat (Claude's choices there; the owner can veto) · *answers `handoffs/harness-questions.md`*
- **The sample passed** `harness cards check`, so the other 34 cards are converted (features draft 5). F-47's Side effects now name `production` as its own item.
- **Shared fixtures:** a later card's acceptance tests may import an earlier, merged card's `test/fixtures/fNN/`, read-only.
- **The AI key stays with the app.** `limits.paid_calls.openrouter.spend` is `/api/ops/spend`, which the harness reads after each check with the environment's test credentials; the key's own limit at OpenRouter (O-4) stays the hard ceiling.
- **Credentials reach smoke and recording commands** as `PORTRAITS_OPS_KEY`, `PORTRAITS_TEST_LIBRARY_KEY` and `PORTRAITS_TEST_ADMIN_PASSWORD`, with the copy's address as `{url}` and `HARNESS_URL`, and `HARNESS_ENV` (`staging` or `preview`). A recording that needs a deployed copy has `{url}` in its command (F-50).
- **Production is promoted only after a card whose Side effects say `production`** (F-47, and later fixes), never after every merge. The first run of `northflank/production.json` is part of the release: the release notice names it, so the 24-hour veto covers it, and the conductor runs it. No separate owner step.
- *(Superseded by D-72: there's no release flow.)* **Release flows take the commit** through Northflank's API; the harness's H3 permissions test proves it, with a `production` branch as the fallback.
- **R2 with prefixes, empty seeded preview databases, three sets of test credentials and a 3-day preview lifetime** are all fine. The liveness route belongs to Northflank's settings only.

Claude's choices made while converting the cards (proposed):
- **Only F-01 changes `package.json`.** It installs every package in architecture.md's new package list and names every npm script later cards fill in. The real `harness cards check` flags two cards owning `package.json` unless one depends on the other, although the harness's instructions say that overlap is allowed; this sidesteps it.
- **F-36 depends on F-03** (its health answers are checked against the contract), and **F-41 depends on F-30**: F-41 now also makes `renderPortrait`, the whole code recipe in one call, which F-16's parity check and the pipeline use.
- **F-35's suggestions** are kept on the teacher's record (`suggestion`), and **F-46's suggestions page** makes the CSV from them, so the admin site needn't depend on F-35, which is parkable.
- **Product-side test helpers:** F-03's `checkAgainstContract`, F-17's `createStubModelClient` and F-37's `createFakeBucket`, beside F-04's `openTestDb`.
- **After an independent review of the converted cards** (16 points, all taken): one context, F-04's `Ctx` with `makeTestCtx`; queue priority (requests first); F-23's `draftOriginal` and the sources' `fetchById` for the library's requests (F-10 and F-34 now depend on F-09); F-24's `writeRecordJson`; async signatures where a call may wait; the parity tolerances from each reference's own `.json`; counters for tests; static layout checks for 390 px instead of a browser; replay matched on normalised URLs; the seeded test credentials' storage named; `renderPortrait` takes the owner's framing; RUN-10 back in F-17's Covers, with the teacher and run in `checkCaps`.

→ features draft 5, `harness.yaml` (`spend`), architecture (packages; modules), T-07 (`suggestion`), the build plan (credentials), `handoffs/harness-questions.md`

## From the harness chat: the Northflank layout (2026-10-23, evening)

**D-72 · 2026-10-23 · The two Northflank projects in the harness's layout (harness HD-70)** · harness chat (Claude's choices there; the owner can veto) · *supersedes parts of D-70 and D-71*
- **Staging:** one build service, building the app's `Dockerfile` from GitHub, with "share build access with other projects" on; web and worker deployment services on its builds; Postgres; test secrets; and the preview blueprint `pr-copy` for pull-request copies, lasting a few hours (we set 6), with its own database and a web service with a public port. No combined service, since Northflank can't roll one back.
- **Production:** web and worker deployment services on the staging build service's shared builds, with production's own Postgres and secrets. Promotion puts the exact build staging tested there; nothing is rebuilt.
- **Nothing about the layout is in the repo or `harness.yaml`.** The owner sets it up with the harness chat when F-36 comes near (O-8), and `harness hosting connect` finds the services and checks each token reaches only its own project.
- **At release the harness only deploys the build.** It runs no release workflow, so anything else a release needs runs from the app itself.

Claude's choices that follow (proposed):
- **Migrations run at start-up,** in both services, under a Postgres advisory lock; still additive only. No migrate job.
- **No Northflank jobs at all:** the nightly schedule is a timer in production's worker, at the set hour, never two at once (RUN-08). So production is just two deployment services and Postgres.
- **No backup step before a release.** Northflank's daily backup of production's database is the safety net; additive migrations mean a rollback never needs one.
- **F-36 makes a `Dockerfile`** and `docs/northflank-setup.md` (each service's start command, port, health checks and secret group) instead of templates; `northflank/` is no longer a protected path.

→ RUN-01, RUN-08, RUN-10, RUN-12, OUT-12, architecture (Northflank layout), `harness.yaml`, F-01, F-25, F-31, F-36, F-47, O-8, the build plan's §4, the release checklist, HT-03..HT-16, HT-33

**D-73 · 2026-10-24 · Three hosting rules from the harness's Northflank test (harness HD-71)** · harness chat (Claude's choices there; the owner can veto) · *adds to D-72*
- **Every resource a `pr-copy` copy makes is named after the copy** (`${args.previewId}-db`, `${args.previewId}-web`, …). A fixed name let a test copy take over staging's resource of that name; `harness hosting connect` now refuses such a blueprint. Our copies link the standing `preview` secret group (made once by the owner) and use the bucket prefix `${args.previewId}/`.
- **The harness's two API roles carry project permissions only,** each restricted to its own project, with the owner as a confirmed member; no team permissions (roles, members, tokens, billing).
- **CD is off** on staging's and production's deployment services: the harness puts the chosen build on them through Northflank's API.

→ architecture (Northflank layout, Secrets), O-8, the build plan's §4, the release checklist, `harness.yaml` comment, HT-04, HT-33

## The owner's new direction: built by Claude, run on the workstation (2026-12-09)

**D-74 · 2026-12-09 · Claude builds the tool directly; the Coding Harness is out** · owner ("I no longer want to wait for the coding harness to make this project") · *supersedes D-62..D-66, D-69, D-71..D-73 and the harness parts of D-01, D-11, D-12 and D-15*
- Claude builds it card by card the way it builds Library-AI Rev1 (Rev1's `brain/reference/build-process.md`): for each card a fresh test author writes the locked tests first, a fresh builder builds to them, a fresh reviewer signs off (and a second fresh look at any fix commits); Claude merges cards into the phase branch; the owner merges one pull request per milestone after a Gemini Neon audit is triaged. Copied into `brain/reference/` (the playbook and the two briefs).
- The code is built and tested in Claude's cloud workspace, which can install the Python packages (checked 2026-12-09: Python 3.13, OpenCV 5.0 with `FaceDetectorYN`); no check runner on the workstation is needed until the install. Live checks run on the workstation in Phase 6.
- `harness.yaml`, the harness instructions and setup guide, the throwaway test and the harness questions move to `brain/history/harness/`. Library-AI's readiness gate G10 (a harness run on this tool) no longer applies here; Rev1's chat decides what replaces it.

**D-75 · 2026-12-09 · It runs locally on the AI workstation, not on a web server** · owner ("I also no longer see a need for this to run on a web server, but I want to run it locally on my AI workstation") · *supersedes D-31 (fully hosted), D-35, D-36, D-70 and the hosting parts of D-42, D-53, D-55 and D-57*
- One install on the owner's Ubuntu AI workstation: no Northflank, no environments, no staging, no pull-request copies, no web-triggered jobs, no R2 buckets of its own.
- **Files on the archive drive** (`/archive/portraits/`), snapshotted and backed up with the workstation's backups; the off-site copy follows the library's (for now the Google Drive copy; owner: "backed up in the cloud").
- It follows the workstation's rules (`AI-Workstation/brain/hermes-architecture.md`, `brain/security.md`): its own no-login system account, network only to the hosts it needs, long runs as systemd units at low priority, the worker card only when sermon, music and library jobs aren't using it, paused during calls and on UPS battery. The workstation's own planning installs it (hand-off: `brain/handoffs/workstation.md`).

**D-76 · 2026-12-09 · Portraits are pushed to the library through the workstation, like the books** · owner ("I will push the portraits to the library app as I am currently building the library books themselves to push, through my Hermes app which runs locally") · *supersedes D-37's API and D-44's "the library pulls"; reverses D-38's direction*
- The tool no longer serves an API. It writes each finished portrait as a **delivery package** (its files and a manifest), and the workstation ships packages to the library's intake bucket, the route library-pipeline's books take (`library-pipeline: Library-AI hand-off.md`, package contract draft 1). Claude's choice: the same intake bucket, under `portraits/`.
- **The library's decisions come back by the tool asking for them**: it polls a small library endpoint for approvals, turn-downs, try-again notes, find-another and pasted links, and the main-portrait choice, and applies each once. Only outgoing connections; nothing on the workstation is reachable from the internet.
- Rev1 must adopt the receiving side (its PORT-090 and SEC-077 have the library pulling from a hosted tool; none of it is built yet): hand-off `brain/handoffs/library-api.md`.

**D-77 · 2026-12-09 · The owner's interface is a Portraits section in the nexus-ai app** · owner ("my nexus-ai app")
- It copies the library section's design (`AI-Workstation/plan/library-pipeline-in-hermes.md`): the tool's commands answer in JSON; long runs are units the app starts through a control socket only the app can open; Hermes may read status but never starts, ships or spends; those are the owner's taps. The admin website, its login and its pages are withdrawn. Approving portraits stays in the library's own queue.

**D-78 · 2026-12-09 · Python, not TypeScript** · *fixed*: Claude's suggestion, confirmed by the owner 2026-12-09 23:10 (Q-33: "Yes to all your recommendations") · *supersedes D-57*
- D-57 chose TypeScript so the harness would rehearse the library's toolchain; that reason is gone. Python fits the workstation: the nexus-ai app is plain Python with SQLite, library-pipeline is Python, the workstation's image tools are Python, and the prototype is Python, so the recipe is moved into the package rather than ported (Phase 3's porting spike and its OpenCV.js traps go).
- **SQLite** (one file, WAL) for the records and the queue; files on disk. Python from the workstation's own system Python in the tool's venv.

**D-79 · 2026-12-09 · Local models first, the cloud only as a fallback** · *fixed*: confirmed by the owner 2026-12-09 23:10 (Q-33) (Claude's suggestion, from research of 2026-12-09; the owner asked for local models, preferring local unless the cloud is "dramatically better")
- **The checks** (pre-check, same photograph, draft check, note kind): **Qwen3.8-27B** with its vision file, served by llama.cpp's `llama-server` (ROCm build) on the worker card, an OpenAI-style endpoint on the workstation; shared with library-pipeline's planned vision model. Fallback **Gemma 4 31B**. Code decides first where it can (the frequency check for a printed screen; face and feature matching for the same photograph).
- **Enhance**: a fixed local chain instead of a generative edit: the recipe's own descreen and scratch clean-up, **Real-ESRGAN x4plus** (already on the workstation), then **BiRefNet** matting (already installed) for the cut-out; the existing alignment and drift check stays. Fallback for badly damaged photos: **Qwen-Image-Edit-2511** (Apache-2.0) through ComfyUI. The cloud image model through OpenRouter only as a last resort, behind a setting.
- **Cut-out**: BiRefNet; no generative call.
- **Not to be used, for their licences:** CodeFormer, RMBG-2.0, the 4x-UltraSharp upscalers, FLUX.1 Kontext [dev].
- **Each step moves to local only after a side-by-side test** against the cloud on about 30 portraits (a Phase 6 card); OpenRouter and its key become optional.

→ everything: CLAUDE.md, requirements, architecture, contracts, build plan, cards (features draft 6), release checklist, hand-offs

## The owner's answers to the round's questions (2026-12-09, 23:10)

The owner: "Yes to all your recommendations. Please proceed."

**D-80 · 2026-12-09 · The existing `library-ship` account ships portraits too** · owner, on Claude's recommendation (Q-30)
- `library-ship` also copies `/archive/portraits/Outgoing/` to the intake bucket under `portraits/`, files first, manifests last; no separate portraits ship account or unit. It uses a key limited to `portraits/` if R2 allows one, otherwise its existing bucket-limited key. The tool itself never holds an upload key (OUT-15).
→ `handoffs/workstation.md`, Q-30, O-15

**D-81 · 2026-12-09 · Python 3.13 and newer** · owner, on Claude's recommendation (Q-31)
- `requires-python = ">=3.13"`, using nothing newer than 3.13, so the code tested in Claude's cloud workspace (3.13) runs on the workstation's 3.14. `portraits doctor` reports the version.
→ F-01, architecture

**D-82 · 2026-12-09 · One shared vision model on the worker card** · owner, on Claude's recommendation (Q-32); the workstation's planning writes the unit
- One `vision-model.service` (llama-server, ROCm build; Qwen3.8-27B with its vision file, Gemma 4 31B on request for the same-family rule) serves library-pipeline and the portraits. The portraits are a lower-priority client and hold `/run/workstation/busy.d/portraits` only while they use the worker card (RUN-15).
→ `handoffs/workstation.md`, Q-32, F-17

The owner also agreed with Q-29's proposal (Rev1 adopts the receiving side as written); it stays open until Rev1's chat adopts it.

**D-83 · 2026-12-11 · Claude merges milestones 1–4; another review before Phase 5** · owner ("Please merge the pull requests yourself. I am going to do another round of review before proceeding.")
- For this milestone only, Claude merged the four milestone pull requests into `main`, in order (#1–#4), after Neon's fixes. Each phase branch first took `main` in, so each pull request had one merge base (the phase branches had been merged into each other, which GitHub reads as a conflict); no code changed in those merges. The standing rule, that the owner merges milestones, is otherwise unchanged.
- Phase 5 waits for the owner's next review round of `main`.
→ `status.md`, `reference/build-process.md`

**D-84 · 2026-12-12 · Claude merges the round 2 fixes; Phase 5 starts** · owner ("Please merge, then proceed with phase 5.")
- Claude merged pull request #5 (`fixes-round-2`, Neon's round 2 audit fixed) into `main`, at the owner's request, as with D-83. `main`'s code is the tested tip (2,003 passed).
- Phase 5 starts on `phase/5-pipeline`, branched from `main`. The standing rule (the owner merges milestones) is otherwise unchanged.
→ `status.md`

## The owner's view of the portraits (2026-12-12, T-28)

The owner asked, after Neon's Phase 5 audit, for the nexus-ai app's Portraits section to "explore the list of teachers we have portraits for, view the versions of the portraits we are storing", to "set a preferred version of the portrait for each use case - original, halftone and cropped (background removed)", for "a way to download a copy from within the app", and for "a way to add a teacher to fetch and process their portraits. They can be added to the queue, and we can either run the queue now or schedule it. We will need an input tool to bring the list of current teachers in." Claude proposed how; the owner answered (2026-12-12, 23:10): "Don't add a new thought check, some of the teachers won't be tied to the moment (like Emerson). Omit the face check too. Add the cut out version. The tool would have it's own list suppliment. Develop a plan to build these next before we install."

**D-85 · 2026-12-12 · A cut-out photo version** · owner ("Add the cut out version")
- Every portrait also gets a **cut-out photo**: the photograph itself in the halftones' square crop, cut out along the figure, on transparency, with no dots and no line, at 1,000 and 500 px (`cutout-1000.png`, `cutout-500.png`). It is made by code from what the draft already has (the restored copy, or the original, and the matte), with no model call and no new recipe setting (STY-10).
- ~~It goes to the library too~~ (Claude's proposal, 2026-12-12) → **kept on the workstation only** (owner, 2026-12-13: "I don't see any use for the cut out portraits in the library at this point. Save them on the workstation for now until we need them later."). The cut-out is never packaged; the package contract is unchanged. Sending it later is an additive change to the contract, agreed with Rev1 then.
- No portraits exist yet (nothing is installed), so there is nothing to back-fill.
→ STY-10, OUT-11, OUT-15, F-63

**D-86 · 2026-12-12 · The tool keeps its own list of added teachers** · owner ("The tool would have it's own list suppliment")
- Beside library-pipeline's `authors.csv` (still read-only, IN-12), the tool keeps the owner's **added teachers** in its database: added one at a time from the app, or imported from a CSV in `authors.csv`'s own columns. Both lists make one set of teachers; a person on both is one teacher, and `authors.csv`'s row wins for its fields (IN-14, IN-15).
- An added teacher is checked and searched by exactly the same rules as any other (SRC-03, SRC-05, SRC-06, IN-04, IN-13).
→ IN-14, IN-15, F-64

**D-87 · 2026-12-12 · No added identity checks** · owner ("Don't add a new thought check, some of the teachers won't be tied to the moment (like Emerson). Omit the face check too.")
- Claude had proposed a New Thought context check on Wikidata ids and a face-consistency check across a teacher's photographs. Neither is built. The match rules stand as they are: certain links only (SRC-03), name with exact dates or the LoC name id (SRC-05), the Wikidata id checked and, when found by the tool, agreed with the LoC name authority and told apart by key works (SRC-06), the pre-check, and the library's approval with "not this teacher" (IN-07).
→ T-28

**D-88 · 2026-12-12 · Preferred versions, browsing, downloads and the queue in the app** · Claude's proposal, not objected to by the owner (*proposed*)
- **Preferred versions:** for each teacher, the owner picks one portrait for each use: `original`, `halftone` and `cutout`. Kept by the tool, apart from the library's main portrait, and written to `System/preferred.json` for the box's other tools (RUN-17).
- **Browsing and downloads:** read-only commands list the teachers and show one teacher's portraits with every file, its download name and how it was matched; the app serves downloads from `/archive/portraits/`, which it already reads (RUN-18).
- **The queue:** "Run now" is `run --teachers`; "Add to tonight" queues teachers first for the next run; a one-off run at a chosen time is the workstation's helper starting the run unit then (RUN-19).
→ RUN-14, RUN-17, RUN-18, RUN-19, F-65..F-68

**D-89 · 2026-12-12 · Phase 5b before the install** · owner ("Develop a plan to build these next before we install.")
- The work is **Phase 5b, "The owner's view"**: seven cards (F-63..F-69) with a gate, built with the same process as Phase 5, on `phase/5b-owners-view`, from `phase/5-pipeline`'s tip, so it doesn't wait for pull request #6. Its milestone is its own pull request, after Neon's audit.
- The workstation install starts after Phase 5b's milestone merges, so it installs both, and the app's planning builds the Portraits section once, from the updated hand-off (§6).
→ `plan/build-plan.md`, `plan/features.md`, `handoffs/workstation.md`

**D-90 · 2026-12-13 · Phase 5's milestone merged by Claude** · owner ("Merge, then tell me what else we have to do to get this running.")
- Claude merged pull request #6 (`phase/5-pipeline`, with Neon's Phase 5 fixes D1–D6; 2,510 tests passing) into `main`, as the owner asked, as for D-83 and D-84. The cut-out photo stays on the workstation (D-85, amended the same day).
