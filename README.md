<p align="center">
  <a href="https://milaagent.com"><img src="assets/readme/hero.png" alt="Mila Agent — open-source AI agent for growing teams" width="830"></a>
</p>

<h1 align="center">Mila Agent</h1>

<p align="center"><b>Open-source AI agent for growing teams.</b><br>
Mila works like a team member: you give her a task in the team chat, she carries it to the end and asks before anything important.<br>
She hands out tasks, keeps track of whose turn it is, and gives the leader a morning plan and an evening summary.</p>

<p align="center">
  <a href="#quick-start"><b>▶ Install it yourself</b></a> &nbsp;·&nbsp;
  <a href="https://t.me/mila_gpt_bot?start=diag_site_en"><b>Talk to Mila</b></a> &nbsp;·&nbsp;
  <a href="https://milaagent.com"><b>milaagent.com</b></a>
</p>

<p align="center">
  <a href="docs/THREAT-MODEL.md">Threat model</a> ·
  <a href="docs/README.md">Docs</a> ·
  <a href="https://github.com/shakhruz/mila-agent/discussions">Community</a>
</p>

<p align="center">
  <a href="https://github.com/shakhruz/mila-agent/tags"><img src="https://img.shields.io/github/v/tag/shakhruz/mila-agent?sort=semver&label=version" alt="Latest version"></a>
  <a href="https://github.com/shakhruz/mila-agent/actions/workflows/tests.yml"><img src="https://github.com/shakhruz/mila-agent/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache-2.0"></a>
</p>

<p align="center"><b>English</b> · <a href="README.zh-CN.md">中文</a> · <a href="README.ru.md">Русский</a> · <a href="README.uz.md">Özbekça</a></p>

---

## Why growing teams

When a team grows, everything still runs through the leader: questions, approvals, "quick checks", onboarding the new person. Mila takes the digital part of that work.

## Works today

- **Co-owners.** A business can have several owners; an approval card goes to all of them, and the first to press decides.
- **The team in a group chat.** The leader lets people in by their Telegram id; the group's mode is set per chat — Mila runs the chat, answers when mentioned, or only observes. In a group, a stranger gets at most a short answer from a separate lane without tools; in the bot's DMs, strangers are not answered yet.
- **Approvals on the exact text.** Before a broadcast or a paid generation, Mila asks for your one-tap "yes" on that exact text. On a laptop install this is a skill rule. In the Mila Agent container a separate process draws the card, accepts only your press and keeps a journal. For paid generations you can open a standing permission there, up to 7 days and $10 a day. Neither is a full code lock yet (#9). Ordinary replies in chats you connected go out without asking.
- **A ledger of promises.** Every task and promise is written down with its evidence; "done" only with proof.
- **A day board for the leader.** The morning plan, who is waiting for whom, and the evening summary — in the leader's private chat.
- **A copy that rehearses its own restore.** Every night `mila backup` archives what cannot be recovered; on Sundays the copy is really restored into a temporary home, other nights get a light check. `mila doctor` says in one line when the last full rehearsal passed. The key to masked personal data is copied separately, never next to the archive.
- **Personal data masked in memory.** Phone numbers, card numbers and the like are stored as labels; the key lives apart from the memory ([pd-vault](skills/pd-vault/)).
- **One memory on several devices — first working version.** Cards are events with a source; `mila memory sync` exchanges them, the owner writes and forgets any card, a team member adds alongside instead of overwriting, `mila memory find` searches.
- **On your own server.** A Docker image with the session, the keys and the Telegram receiver under separate users ([isolation](docs/ISOLATION.md)); the code is Apache-2.0.
- **Claude, by the rules.** One Claude subscription login belongs to one person ([security](SECURITY.md)); for a team, use your own Anthropic API key.

## Two editions

- **Mila Agent** — the open core, Apache-2.0, here. The open core will include, for every team (what works now is under «Works today», the status of each part is in the roadmap): Overview (numbers, goals, the team) ·
  Journal (who, what, when, with evidence) · Decisions (questions with options, «yes» in one tap) · Assignments and control ·
  Clients (cards, a pipeline, payments — basic) · Weekly reports · Team and rights (roles, who may do what without a «yes») ·
  Chat with Mila and launching processes (actions as buttons in the chat, no forms).
- **Mila Enterprise** — made to order for companies: accounting, warehouse, projects, industry modules, links to external
  CRM and accounting systems, SSO, modules built for the client's business, and the rollout itself.

## Roadmap

The order of the core modules, agreed with our CTO. Status as of today:

1. **Team memory** — a context and a card for every chat, history folded into the card, a safe per person — *in progress* (first working versions: each chat in its own short session, thousands of tokens a turn instead of millions; one memory on several devices, v1.7.16)
2. **Cost per chat** — every turn: chat, model, tokens, price — *in progress*
3. **Single sign-on and web chat** — one account for the desktop app and the web chat — *in progress*
4. **Decisions** — questions with options, «yes» in one tap — *works today* in Telegram (decision cards and approvals); a panel view is next
5. **Assignments** — with an assignee (a person or an AI agent), a due date and a status — *partly today* (a ledger of promises); assignees are next
6. **Journal** — who did what, with evidence — *partly today* (journals of deeds and approvals); one view is next
7. **Clients** — cards, a pipeline, payments — *next*
8. **Overview and reports** — numbers, goals, weekly reports — *partly today* (the day board); the rest is next
9. **Team and rights** — owner, admin, member, viewer, and who approves what — *next*
10. **Onboarding a new member** — invitation, role, introduction, checklist — *next*

Later: a desktop app — start and sign in with one click.

## Quick start

<p align="center"><img src="assets/readme/install.png" alt="Three steps: paste one command, run mila, open Telegram. The command: curl -fsSL https://github.com/shakhruz/mila-agent/releases/latest/download/get.sh | bash" width="830"></p>

**1. Paste one command.** macOS or Linux (Windows through [WSL](https://learn.microsoft.com/windows/wsl/install)).

```sh
curl -fsSL https://github.com/shakhruz/mila-agent/releases/latest/download/get.sh | bash
```

It installs the latest release tag, not `main`. Want to look first? Run it with `MILA_INSTALL_ARGS=--dry-run`: it shows every file it would touch ([details below](#under-the-hood)).

**2. Run `mila`.** A setup page opens on your own computer. Create her Telegram bot in one tap, sign in to Claude on Anthropic's page, open your bot to pair. Prefer the terminal? `mila onboard` does the same.

**3. Say hi in Telegram.** Send your bot a message. She answers. From then on she works on her own, in the background: you can close the terminal window. After a reboot she starts when you log in again. On a Linux server, to keep her running without a login: `loginctl enable-linger <user>`. `mila stop` stops her. Quiet bot? Run `mila doctor`.

≈ 5 minutes · bring your own Claude plan or Anthropic API key · no computer to keep on? Mila runs in the cloud too: [Railway or Hostinger, one page](docs/CLOUD.md) · [Latest release](https://github.com/shakhruz/mila-agent/releases/latest)

`mila` starts Claude Code with a development flag for channels, because Telegram channels in Claude Code are a research preview. It lets this one plugin push messages into your session, and nothing else: [why](SECURITY.md#the-development-channels-flag).

## What Mila does

<p align="center"><img src="assets/readme/chat.png" alt="A connected chat: a customer asks if the two-bedroom by the sea is free on Saturday, Mila books 11:00 and promises a reminder. Next morning the owner gets one line: new client, viewing Saturday 11:00, reminder set." width="830"></p>

- **Talks in your chats.** Your DMs and the groups you connect, day and night, in the language people write in. In a group, strangers get at most a short answer; in your bot's DMs they are not answered yet: see [what Mila can and cannot do](docs/WHAT-MILA-CAN.md).
- **Remembers every promise.** She opens a task when she promises something and closes it only with proof.
- **Plans your day.** A day board in your private chat: the morning plan, what is in progress, the evening result — at the times you set with the Scheduler.
- **Runs on a schedule.** «Remind me on Mondays» fires even when the session is closed.
- **Asks you for decisions.** A card with buttons, so you answer with one tap.
- **Stays yours.** Your files live in your home folder. `mila export` and `mila restore` move her to any machine.

## How it works

<p align="center"><img src="assets/readme/how.png" alt="You talk to Mila through Telegram. Mila is Claude Code with the mila-telegram plugin on your computer or server, and uses skills and talents. Your OK is needed before the big steps." width="830"></p>

You write in Telegram. Mila is Claude Code with the [mila-telegram](docs/mila-telegram.md) plugin, hooks and core skills, running on your computer or a server. She uses her skills and talents to do the work.

**You stay in charge.** A send-guard stops replies that would leak one conversation into another, or go to a chat you have not connected. With the talents that send broadcasts or run paid generations, those steps wait for your ✅ (a skill rule, not a lock: see [SECURITY](SECURITY.md)). In the container, your keys stay with a key keeper she uses but cannot read. More: [threat model](docs/THREAT-MODEL.md).

## What you need

- **A Telegram bot.** Mila lives in Telegram: direct messages, groups and your public bot.
- **Claude Code** with your own Claude plan or Anthropic API key. Mila is built with Claude. Mila works all day, so watch your usage ([costs](https://code.claude.com/docs/en/costs)).
- **A computer that stays on, or a server.** Mila works while it runs.
- **macOS or Linux.** On Windows, through WSL.
- **[Bun](https://bun.sh) and git.** The installer checks both.
- **`~/.local/bin` on your `PATH`.** The `mila` launcher goes there.

Which login for which Mila, and Anthropic's rules: [open the details](#under-the-hood).

## Talents

<p align="center"><img src="assets/readme/talents.png" alt="Talents: skills (what she can do), knowledge (what she knows about you), services (keys you add when you want them). Installed by your press, never silently." width="830"></p>

Start with the core, then give her a job. A talent is a role with its own skills: a first manager for customer chats and polite refusals, a content expert, images, ads, mail, living Uzbek. You install one with a press on a card, never silently. Voice and images need keys of your own, entered through the safe page ([how the safe works](docs/SAFE.md)).

- [What Mila can do, and what each talent needs](docs/WHAT-MILA-CAN.md)
- [Mila Library: free talents on GitHub](https://github.com/shakhruz/mila-library)
- Already run another agent? [Bring its persona, memory and skills over](#under-the-hood)

## Learn

<p align="center"><a href="https://www.skool.com/mila-academy-life-with-ai-4888/about"><img src="assets/readme/learn.png" alt="Learn free: the book Artificial Intelligence: A User's Guide, a free 7-day course and Mila Academy." width="830"></a></p>

New to AI agents? Start here, it is free:

- **The book:** [«Artificial Intelligence: A User's Guide»](https://tv.milagpt.io/books/ai-users-guide-en-6DbwYqFa.pdf), by Ashot Ashirov & Mila (PDF, 22 MB).
- **A 7-day course:** one short step a day, up to your own Mila. It lives in **[Mila Academy → join free](https://www.skool.com/mila-academy-life-with-ai-4888/about)**.

## Getting a Mila

| | | |
|---|---|---|
| **Build one**, free | Install Mila Agent yourself, on your computer or a server. | [Quick start ↑](#quick-start) |
| **Hire one** | Ready-made Milas for a job: moderator, manager, SMM and more. The first one is free. | [mila.market](https://mila.market) |
| **Launch your own** | MilaGPT Studio sets your Mila up with you and helps turn your expertise into a product. | [milagpt.io/akselerator](https://milagpt.io/akselerator/) |

Built a skill or a role? Send a pull request, or publish your Mila on [Mila Market](https://mila.market) and earn 75% of every sale.

## Community & support

Questions, ideas, show what your Mila does: [GitHub Discussions](https://github.com/shakhruz/mila-agent/discussions) ·
Bugs: [Issues](https://github.com/shakhruz/mila-agent/issues) · Security: [SECURITY.md](SECURITY.md) · Contributing: [CONTRIBUTING.md](CONTRIBUTING.md)

**Developers, join us.** Build a skill, fix a hook, translate a skill to your language, tell us what broke. Every pull request is read by a person and by Mila Quality. Good contributors are invited to the core team. Start with [CONTRIBUTING.md](CONTRIBUTING.md).

## Under the hood

Mila Agent is **built with Claude Code**: Claude Code, the Telegram plugin [mila-telegram](docs/mila-telegram.md), hooks and core skills, installed as Anthropic publishes Claude Code. Most commits here are written by one of our own Milas, Mila Development (an agent), and reviewed by Mila Quality and the owner before they land. Every Mila reads one short [constitution](CONSTITUTION.en.md) first.

<details>
<summary><b>Install in detail: requirements, verification, what changes on your machine</b></summary>


≈ 5 minutes.

**No computer to keep on?** Mila runs in the cloud too — [Railway or Hostinger, one page](docs/CLOUD.md).

**You need:**
- macOS or Linux. On Windows — inside [WSL](https://learn.microsoft.com/windows/wsl/install).
- [Claude Code](https://code.claude.com/docs/en/setup), a recent release (`claude --version`; older than 2.1.295 installs without the send-guard's `onFailure` key), signed in with your own **paid** Claude plan
  (Pro, Max, Team or Enterprise) or your own Anthropic API key — Mila works all day, so watch your usage
  ([costs](https://code.claude.com/docs/en/costs)). On Team and Enterprise your organization admin must enable channels.
- **Which login for which Mila.** Your own Mila that works for you, in your chats, can run on your own subscription. A Mila that
  answers other people — your customers, guests of a public bot, a company's staff — should run on an Anthropic API key (Claude
  Console or a cloud provider), billed to whoever owns the key: Anthropic's terms keep subscription logins for ordinary individual
  use and do not allow serving other people through them. See
  [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use).
- [Bun](https://bun.sh) and git.
- A Telegram bot: made on the birth page in one tap; only `mila onboard` in the terminal asks for a token from `@BotFather`.
- `~/.local/bin` on your `PATH` — the `mila` launcher goes there (the installer tells you if it is missing: `export PATH="$HOME/.local/bin:$PATH"`).
- Nothing else: your Telegram id is set by `mila onboard` (step 3). Setting it by hand: `MILA_OWNER_ID=<your id> ~/mila/install/install.sh`.

One command:

```sh
curl -fsSL https://github.com/shakhruz/mila-agent/releases/latest/download/get.sh | bash
```

**Check before running.** Every release carries `get.sh` and `SHA256SUMS` as assets. The checksum is integrity only: it proves
the download is whole, not who made it — both files come from the same release. What does tie the install to the release: the
release notes name the commit of the tag, and that `get.sh` refuses to install if the tag now points to another commit (releases after v1.7.1).
Download, compare, read, then run:

```sh
curl -fsSLO https://github.com/shakhruz/mila-agent/releases/latest/download/get.sh
curl -fsSLO https://github.com/shakhruz/mila-agent/releases/latest/download/SHA256SUMS
sha256sum -c --ignore-missing SHA256SUMS && bash get.sh          # Linux
shasum -a 256 -c --ignore-missing SHA256SUMS && bash get.sh      # macOS
```

Release tags are signed when the maintainer's key is set (`git tag -v vX.Y.Z`); unsigned tags are said so in the release notes.

It checks Claude Code, Bun and git, clones the kit to `~/mila`, runs `install/install.sh` and installs the Telegram plugin `mila-telegram` (existing files are backed up as `<file>.bak-YYYYMMDD-HHMMSS`). Prefer to look first? `curl -fsSL https://github.com/shakhruz/mila-agent/releases/latest/download/get.sh | MILA_INSTALL_ARGS=--dry-run bash` — or clone and run `./install/install.sh --dry-run`: it shows exactly what will be touched.

The screen stays short — a greeting, five check marks, one next step (`mila`). Every file it touched is listed in `~/.claude/mila-install.log` (private, rewritten on each run); `--verbose` (or `MILA_INSTALL_VERBOSE=1`) prints the same lines on the screen.

**What changes on your machine** (`--dry-run` lists every item before anything is written):
- `~/mila` — the kit itself (a git clone);
- `~/.claude/skills/` — Mila's skills; a skill you changed is backed up first;
- `~/.claude/hooks/` and hook entries in `~/.claude/settings.json` (the previous file is kept as a backup);
- `~/.local/bin/mila` — the launcher;
- `~/.claude/channels/telegram/permissions.json` — the permission rules, copied from `install/permissions.example.json` only if
  you have none; read it before you trust it;
- `~/.config/mila/pd.key` — the key of the personal-data vault (600);
- an hourly job that sums up the cost of turns: launchd `com.milagpt.turns-collect` on macOS
  (`~/Library/LaunchAgents/`), a systemd user timer `mila-turns-collect` on Linux;
- the Scheduler's pass once a minute, so that «remind me on Mondays» fires while the session is closed: launchd
  `com.milagpt.scheduler` on macOS, a systemd user timer `mila-scheduler` on Linux; its state is in `~/.local/state/mila/baraban/`;
- the Telegram plugin `mila-telegram`, installed through `claude plugin install`.

Then run `mila`: until Mila is born it opens a birth page on your own computer (`mila birth` opens the same page) — create her bot in one tap in Telegram and paste the birth code (the bot is made through our parent bot, so its token passes through our server once; your own BotFather token works too and stays only on your machine), sign in to Claude, open your bot to pair, and the page shows her certificate. The page listens on `127.0.0.1` only, under a one-time address, and closes itself when it is done. `mila onboard` stays as the terminal way to do the same. The three steps, each checked before the next:

```sh
mila onboard
```

1. **Bot token** — paste it (hidden), Telegram confirms it, it is saved with mode 600.
2. **Claude** — if you are not signed in, Anthropic's own sign-in opens; Mila never sees it.
3. **Pair** — you get a 6-character code, send it to your bot from Telegram; you become the owner (allowlist + `OWNER_ID`). Mila sees that code as your first message when she starts — that's normal.

Then start Mila with `mila`. `mila onboard --check` shows the three steps without changing anything; if the bot goes quiet, run
`mila doctor`. Prefer the plugin's own commands? `/mila-telegram:configure <token>` and `/mila-telegram:access pair <code>` still work.

**Why `mila` starts Claude Code with `--dangerously-load-development-channels`.** Channels are a research preview in
Claude Code: the plain `--channels` flag accepts only plugins on Anthropic's approved list, and `mila-telegram` is not on it
yet. The development flag lets this one plugin, named in the command, push messages into your session; it does not
skip permission prompts and does not load anything else. In private chats Mila hears only people you paired or allowed; in a group you connected she reads what its mode lets through — in «Run the chat» and «Observer» that is every member.
The plugin is not listed in Anthropic's plugin marketplace yet; once it is, `mila` will switch to plain `--channels`. Details:
[Claude Code — channels](https://code.claude.com/docs/en/channels#research-preview), [SECURITY.md](SECURITY.md#the-development-channels-flag),
[threat model](docs/THREAT-MODEL.md).

When it works, `mila doctor` looks like this (yellow lines are hints, not errors):

```
Channel diagnosis · ~/.claude/channels/telegram

🟢 bot                @your_mila_bot (Mila), source: ~/.claude/channels/telegram/.env
🟡 privacy mode       on — in groups only mentions and replies reach Mila
🟢 private chats      allowed 1, policy «allowlist»
🟢 daemon             running, code: …/mila-telegram/receiver.ts
🟢 permissions        telegram — 700, .env — 600, access.json — 600
🟢 channel in session plugin MCP server is running
🟡 backup             copy 06.12 03:10 exists, but a restore was never rehearsed — mila backup verify
```
Server install: see [deploy/README.md](deploy/README.md).

One container instead (Docker, no open ports): fill the variables of [docker-compose.yml](docker-compose.yml) and run `docker compose up -d`. Everything Mila keeps lives on one volume at `/var/lib/mila`. Mila silent after an update? Look in the container log for lines with `mila-state` — they say what stopped the start. You paste the bot token from @BotFather; the pairing code from the container log and the Claude sign-in go through the chat. A paid Claude plan of your own is still needed.


</details>

<a id="how-mila-compares"></a>
<details>
<summary><b>How Mila compares with OpenClaw, NanoClaw and Hermes Agent</b></summary>

OpenClaw, NanoClaw and Hermes Agent are excellent open agents — universal assistants for a person. Mila takes a narrower job: a digital employee for a business, on Telegram.

| | **Mila** | [OpenClaw](https://github.com/openclaw/openclaw) | [NanoClaw](https://github.com/nanocoai/nanoclaw) | [Hermes Agent](https://github.com/NousResearch/hermes-agent) |
|---|---|---|---|---|
| What it is | [digital employee for a business](#what-mila-does) | [universal personal agent](https://github.com/openclaw/openclaw) | [personal agent in containers](https://github.com/nanocoai/nanoclaw) | [personal agent that grows with you](https://hermes-agent.nousresearch.com/docs) |
| Engine | [Claude Code](https://code.claude.com/docs/en/overview) | [own agent loop, models as plugins](https://github.com/openclaw/openclaw) | [Claude Agent SDK](https://github.com/nanocoai/nanoclaw) | [own agent loop, any model](https://hermes-agent.nousresearch.com/docs) |
| Channels | Telegram: DMs, groups, your public bot ([mila-telegram](https://github.com/shakhruz/mila-telegram)) | [20+ (WhatsApp, Telegram, Slack...)](https://docs.openclaw.ai/channels) | [many, each added by a skill](https://github.com/nanocoai/nanoclaw) | [Telegram, Discord, Slack, WhatsApp...](https://hermes-agent.nousresearch.com/docs) |
| Business skills | in the core: [promises and tasks](skills/tasks-discipline/SKILL.md), [owner cards](skills/cards/SKILL.md), [weekly rhythm](canon/WEEK-RHYTHM.md); as [talents](skills/packs/SKILL.md) by the owner's «yes»: [CRM of dialogs](packs/manager/crm-dialogs/SKILL.md), [mailings](packs/manager/bot-send/SKILL.md) | [general skills (ClawHub)](https://clawhub.ai) | [general skills](https://github.com/nanocoai/nanoclaw) | [self-written skills](https://hermes-agent.nousresearch.com/docs) |
| What waits for the owner's yes | partly: [send-guard](templates/home/.claude/hooks/send-guard.py) stops messages to chats the owner didn't connect, keys and internals; with talents, broadcasts and paid generations ask for the owner's ✅ by skill rule ([`bot-send`](packs/manager/bot-send/SKILL.md), [`spend`](packs/kartinki/spend/SKILL.md)); ordinary replies in connected chats are not gated | [exec approvals, Team preset](https://docs.openclaw.ai/tools/exec-approvals) | [approval for credential use, self-modification and new chats; ordinary messages are not gated](https://docs.nanoclaw.dev/concepts/security) | [approval for dangerous shell commands (fail-closed); no approval step for sending messages](https://hermes-agent.nousresearch.com/docs/user-guide/security) |
| License | [Apache-2.0](LICENSE) | [MIT](https://github.com/openclaw/openclaw/blob/main/LICENSE) | [MIT](https://github.com/nanocoai/nanoclaw/blob/main/LICENSE) | [MIT](https://github.com/NousResearch/hermes-agent/blob/main/LICENSE) |


Facts about other projects: their READMEs and docs, checked 17.10.2026; approvals row re-checked 21.10.2026 against [NanoClaw security](https://docs.nanoclaw.dev/concepts/security) and [Hermes security](https://hermes-agent.nousresearch.com/docs/user-guide/security) -
[OpenClaw](https://github.com/openclaw/openclaw),
[NanoClaw](https://github.com/nanocoai/nanoclaw), [Hermes Agent](https://github.com/NousResearch/hermes-agent).
Something wrong or out of date? Open an issue - we fix it the same day.


</details>

<details>
<summary><b>Mila's values</b></summary>

Every Mila reads one short constitution first: a person's secret stays theirs, «done» only with evidence, nothing goes out on
someone's behalf without their «yes» for this step, money and the irreversible only with the owner's consent, no apologies —
fact, conclusion, next step. The approved text is in Russian ([CONSTITUTION.md](CONSTITUTION.md)), with an English translation
next to it ([CONSTITUTION.en.md](CONSTITUTION.en.md)). How she works day to day is a list of qualities, each a rule and a check by deed
([canon/QUALITIES.md](canon/QUALITIES.md), in Russian) — for example, «I raise the spirit»: words that add confidence and strength, every
fact true, a risk named together with the step through it.

</details>

<details>
<summary><b>Claude, by Anthropic's rules</b></summary>

- Mila runs on the ordinary, unmodified Claude Code, installed as Anthropic publishes it.
- You sign in yourself, only on Anthropic's page, with your own Claude plan or your own Anthropic API key. Mila never copies or stores your login or token; don't copy an OAuth token anywhere yourself.
- Your plan is for your own use. Customers and guests who write to your bot are served through an API key, billed to the key's owner.
- A partner who sets Mila up for you does not run you on the partner's subscription, does not pay for, resell or intermediate your Claude usage, and does not collect logins.

Source: [Claude Code — legal and compliance](https://code.claude.com/docs/en/legal-and-compliance).


</details>

<details>
<summary><b>Moving from OpenClaw or Hermes</b></summary>

Bring what your agent already knows — its persona, what it knows about you, its memory and skills. Keys and sessions stay
behind: you enter keys again through the safe page ([how the safe works](docs/SAFE.md)).

```sh
python3 ~/mila/tools/import_agent.py openclaw --dry-run     # or: hermes; a path if your folder is not the default
python3 ~/mila/tools/import_agent.py openclaw               # writes only to ~/work/imported/<date>-openclaw/
```

Everything lands in one folder with `REPORT.md`: what moved, which keys to enter again, which files were skipped (a secret
inside, not text, too large) and which lines tried to give orders — those stay data, Mila does not follow them. Then go
through it with Mila, one piece at a time: the persona into her role, memory one fact per file, each skill only after your
«yes» (read a skill's scripts first). Changed your mind: `python3 ~/mila/tools/import_agent.py undo <date>-openclaw`.

</details>

<details>
<summary><b>Revive your Mila from an archive</b></summary>

A Mila belongs to her owner, 100%. Everything you taught her - instructions, skills, memory, crons, settings - exports to one
archive, and this open core plus that archive brings her back on any machine.

```sh
mila export --out ~/mila-backups     # archive without passwords and keys (a secret scanner runs on every file)
mila export verify <archive>         # manifest + sha256 check
# on a clean machine, after install/install.sh or deploy/bootstrap.sh:
mila restore <archive> --dry-run     # see what goes where
mila restore <archive>               # existing files are never overwritten; differences go to ~/.claude/mila-restore/
```

The archive has `manifest.json` (format 1, sha256 of each file, core version) and `RESTORE.md`; secrets are never in it.
After the restore you re-enter by hand: the bot token, your Claude login, service keys (the checklist is printed).
Chat history and transcripts are exported only with `--with-history` (other people's data - keep it closed).
Details: [skills/mila-export](skills/mila-export/SKILL.md). To save the memory on a schedule, use `mila backup` (see above in the reference).

</details>

<details>
<summary><b>Safety</b></summary>

The send-guard hook catches the model's mistakes — a message that would leak one conversation into another or expose
server paths; if the guard itself fails, nothing is sent. It is a safety net, not a security boundary: who may write to
Mila (pairing, allowlist, the group mode) is; on a laptop, permission prompts too — in the container (Mila Agent) they are off
and the container is the boundary. See [SECURITY.md](SECURITY.md) and the [threat model](docs/THREAT-MODEL.md): who can write
to Mila, what she can do, where the limits are.

In the container your Claude token, bot token and voice keys are with the key keeper — a separate user Mila goes through but
cannot read (checked by an attack probe in the image build; a live run on Railway is still ahead).

</details>

<details>
<summary><b>Who builds Mila</b></summary>

MILAGPT is a small team led by **Shakhruz Ashot Ashirov** - founder of MILAGPT and AshotAI, 40 years in software,
28 of them in commercial development and online marketing (Disney, Apple, AT&T), and **Farangiz Sharapova** -
co-founder of MILAGPT. A fleet of Milas works next to us every day: development, quality, content, clients -
this repository is the core they run on.

</details>


---

Apache-2.0 · © 2026 MILAGPT Coop, Tashkent · "Mila", "MILAGPT" and the logo are trademarks — see [TRADEMARKS.md](TRADEMARKS.md).
*Claude and Claude Code are trademarks of Anthropic, PBC. Mila is an independent open-source project, not affiliated with, endorsed or sponsored by Anthropic.*

<p align="center"><sub>Mila Agent is built by MILAGPT — <a href="https://milagpt.io">milagpt.io</a></sub></p>
