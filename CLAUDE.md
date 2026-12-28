# CLAUDE.md: SheepShed

Starter rules for a new Shepherd Security project, added by the Test Bench from the project registry (`System/projects.json` in fd-ai-system). Bruce replaces this with the real project notes.

## Rules
- **Never commit secrets**: no `.env`, tokens or keys. Keys live in Keeper.
- Design decisions are Bruce's: draft options, never decide. Code to-dos live only in the project's vault `Roadmap/Coding Queue.md`; the Clerk turns them into Issues here.
- Tests run with no network.

## Git (Workshop)
- Minions never push to `main`. Push finished work to `claude/test/<N>-<slug>` with `Closes #N` (or `Part of #N`) in the last commit message; the Test Bench runs the tests and commits green branches into `main`.
- Plain-English commit messages.
