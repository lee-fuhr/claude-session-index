# Changelog

## Unreleased

### ⚠️ One behaviour change: the date shortcuts cover more sessions

`--date`, `--week`, `--days N` and `analytics --week` / `--month` used to compare the session's **start time** against a UTC value; `--date` matched a UTC date prefix. They now describe a **local day range**, and a session matches when it **overlaps** that range.

Searches that used them return more rows than before. On one real index: `sessions find --date 2026-09-17` went from 3 sessions to 6, and `sessions find --week` from 20 to 23. The extra sessions are ones that started before 10:00 local time (at UTC+10, that is the previous UTC day) or that ran into the window from the day before. They were always in the database; the filter was dropping them.

Nothing else changes: unscoped `sessions "query"`, `recent` and `analytics` return exactly what they returned before.

### Added

- **Project groups.** Name a set of folders in `project_groups` in `~/.session-index/config.json`, then filter by the name: `sessions "auth bug" --group myapp`. One product is often several repositories. A session belongs to a folder when its repository root, or any folder it worked in, is that folder or sits under it; `\` vs `/` and drive-letter case don't matter; a folder can be in several groups, and repeated `--group` flags are a union.
- **`sessions groups`** — each group's folders with session counts and activity dates, flagging folders that don't exist (a typo) apart from folders with no sessions yet.
- **`--from` / `--to`** on `search`, `find`, `recent` and `analytics`: local days, inclusive, either optional, matched by overlap so long sessions aren't lost.
- **`--project` on `search` and `recent`** (it was only on `find` and `analytics`). Combined with `--group` it narrows inside the group.
- **Folder columns on `sessions`** — `cwd`, `project_root` (the repository root), `git_common_dir` (tells worktrees of one repo apart), `git_branch` — plus a `session_cwds` table holding every folder a session worked in. The encoded directory name is lossy (`-Users-me-my-app` could be `my_app` or `my-app`); these are the real paths. Added with `ALTER TABLE` after a `PRAGMA table_info` check, so existing databases keep working and fill in on the next `sessions index`.
- **A test suite** (`tests/`, stdlib `unittest`, no new dependencies): `python -m unittest discover -s tests`.

### Fixed

- A `config.json` that isn't valid JSON was ignored in silence, so every configured setting quietly reverted to its default. It now warns on stderr.
- Indexing waits up to 10 seconds for a database lock instead of failing, so a scheduled run and a manual one can overlap.
- Reading commands bring the schema up to date on connect, so a search or a `--group` filter works before the first re-index after an upgrade.

## v0.3.1 — Stop titling everything "## Curation Data"

- **Smarter title auto-generation** — skips markdown headers, agent system prompts, and system caveats when picking a title from user messages. Tries up to 5 messages before giving up.
- Previously, 84+ sessions were titled "## Curation Data" and 20+ were titled "You are QA testing...". Now those get proper titles or null instead of garbage.

## v0.3.0 — Sessions have names now

The biggest annoyance is fixed: most sessions showed "(unnamed)" because only manually-titled sessions had display names. Now titles are auto-generated from compaction summaries or the first user message. Re-index with `sessions index --backfill` to see the difference.

- **Auto-generated session titles** — compaction summaries get parsed (including JSON blobs), and untitled sessions fall back to the first user message. No more walls of "(unnamed)".
- **`--days N` filter** — `sessions find --days 14` for arbitrary date ranges, not just `--week`
- **`--exclude-project` filter** — `sessions find --exclude-project "share memory"` to cut the noise
- **FTS5 crash fixes** — queries with periods (`CLAUDE.md`), hyphens (`session-index`), and reserved words (`index`) no longer crash. All search terms get quoted for safe literal matching.
- **CLI flag parsing fix** — `sessions "query" -n 5` now works correctly (the flag value was getting split from the flag)
- **`npx skills add` support** — skill moved to `skills/session-index/SKILL.md` to match the skills.sh registry convention. Install with `npx skills add lee-fuhr/claude-session-index`.
- **Conversational interface as primary UX** — README and skill rewritten to emphasize the natural language experience in Claude Code. The CLI is still there for power users.

## v0.2.0 — It looks good now

The output got a proper makeover. Conversations read like conversations. Analytics have visual hierarchy. And you don't have to set anything up anymore.

- **One command to rule them all** — `sessions` replaces the old `session-search` / `session-analyze` / `session-index` trio. Plain text defaults to search: `sessions "webhook debugging"` just works.
- Chat-like conversation display with 🧑/🤖 markers — you can actually tell who said what
- Box-drawing characters for session cards and exchange blocks
- Section headers with emoji in analytics (📊 📈 🔧 💬) for scannable output
- Cleaner search results with ◆ bullets and → resume commands
- Auto-indexing on first use — no more separate `--backfill` step, just run any command and it handles the rest
- Better stats display with visual structure instead of raw JSON
- The old commands still work if you prefer them

## v0.1.0 — Initial release

- Full-text search across all Claude Code sessions (SQLite + FTS5)
- Filter by client, project, tool, agent, tag, date
- Conversation context retrieval from session JSONL files
- Analytics: time per client, tool trends, session frequency, topic analysis
- Cross-session synthesis via Anthropic API (optional dependency)
- Live topic capture via Claude Code hooks (UserPromptSubmit, PreCompact, SessionEnd)
- Background indexing via macOS LaunchAgent
- Claude Code skill for natural language session queries
- Configurable paths via CLI flags, env vars, or config file
