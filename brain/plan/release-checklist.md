# Release checklist (the owner's)

The steps around the workstation install and the first delivery that only the owner can do: approvals, sign-ins, secrets and taps (D-75..D-77). Claude says in chat when each one is due, and does every click and command it can itself. Tick them here or in chat. The owner inputs (O-) are in [build-plan.md](build-plan.md) §3.

**Secrets** go in one file on the workstation, `/etc/portraits/env` (owned by root, group `portraits`, mode 640). Open it in your own terminal with `sudo nano /etc/portraits/env`, paste each line, and save. Never paste a key into chat.

## Now (while the build runs)

- [ ] **O-19:** paste [../handoffs/workstation.md](../handoffs/workstation.md) into the AI-Workstation planning chat, and [../handoffs/library-api.md](../handoffs/library-api.md) into the Library-AI (Rev1) chat, so each can plan its side.
- [ ] **O-10:** give Claude the contact email for the tool's User-Agent (one meant for the app). It isn't a secret.
- [ ] **Rotate any old key:** if a key was ever put in Railway or Northflank for this project, make a new one at its provider and switch the old one off. Use only new keys below.

## The install (after Phase 5's milestone)

- [ ] **O-16:** paste the install prompt (the end of the workstation hand-off, as Claude updates it) into the workstation's Claude Code, read its short summary, and run the one `sudo` line it gives you.
- [ ] **O-17:** approve the model downloads it lists (Qwen3.8-27B and its vision file, Gemma 4 31B, and whatever the upscaler and cut-out still need beyond the files the box already has; ComfyUI with Qwen-Image-Edit-2511 can come later, once its licence is checked).
- [ ] **O-18:** approve the firewall exceptions for the `portraits` account (the sources, GitHub, the library's address, OpenRouter only if you use it).
- [ ] **O-9:** a read-only GitHub token for library-pipeline (contents only), as `GITHUB_TOKEN=...` in `/etc/portraits/env`; and the contact email as `USER_AGENT_CONTACT=...`.
- [ ] **O-4 (optional):** the tool's own OpenRouter key as `OPENROUTER_API_KEY=...`, with its limit at OpenRouter set to **$40, no reset**. Skip it to stay fully local; the side-by-side test then compares only what it can.
- [ ] Check: the Portraits section in nexus-ai shows "All set" (`portraits doctor`).

## Phase 6: prove it

- [ ] **The first live run** (F-27): tap **Run** for the few teachers Claude names. Nothing is delivered. Glance at the results in the Portraits section.
- [ ] **The side-by-side test** (F-60): start it as Claude says, from the Portraits section or through the workstation's Claude Code. Look at the boards; each step that compares well switches to local. Veto any switch you don't like, in chat.
- [ ] **The trial board** (F-52): open it in the Portraits section (the tool writes it as data and images; the app draws it). The winner is chosen by the scores; say "veto" in chat if it looks wrong. If engravings look bad, say "turn off engravings" (D-47).

## The first delivery (F-47)

- [ ] **O-11:** once Rev1 has built its side, make the library's portraits key in Rev1's Keys screen (shown once) and put it in `/etc/portraits/env` as `LIBRARY_PORTRAITS_KEY=...`. If the library's address isn't set yet, add `LIBRARY_API_URL=...` too (it isn't a secret; Claude can put it in the settings instead).
- [ ] **O-15:** in Cloudflare (Claude does the clicks; you sign in), make the intake key for portraits (or confirm `library-ship`'s existing key covers `portraits/`; Q-30) and place it in the `library-ship` account's settings in your own terminal, as Claude shows you.
- [ ] Tap **Deliver** for the first few packages, then check the library's approval queue shows them.
- [ ] If a step still uses the cloud: **raise the key's limit at OpenRouter by $100** for the first pass.
- [ ] **Switch on the nightly timer** with the tap in the Portraits section.

## During the first pass (the nights it takes)

- [ ] Each morning, glance at the Portraits section: last night's run, anything waiting, cloud spend if any.
- [ ] When it says the first pass is done and a step still uses the cloud, **switch the key's limit to $30 a month**.
- [ ] Add the suggested ids and dates to `authors.csv` (O-3). They're searched on a later night.
- [ ] Approve or turn down the portraits in the library's own queue.

## After

- [ ] Nothing regular. The Portraits section lists anything that needs you.
