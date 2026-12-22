# if-my-pc-dies design

**Intent.** "If this PC died tonight, what would I lose?" Name what has no other copy, worst first,
so that the person saves the right thing first.

**Goals:** keys, Git projects never sent online, folders outside Git, personal folders outside any
cloud; which disk each is on; one first thing to save.
**Non-goals:** automatic backups, restoring a PC, checking what a cloud really holds, a share card.
**Anti-goals:** opening a key or a document; changing anything; saying "lost" or "safe" when the
script only knows "no copy found" or "folder linked to a cloud".

## Approaches
1. Instructions only, the agent explores: quick to write, slow and different on each run.
2. **A read-only script plus a skill (chosen):** stable, testable, about a minute.
3. A desktop app: usable without an agent, but a much bigger product.

## Rules
- Windows 10/11, Python 3.10+, standard library only. Writes nothing, no network, no `git fetch`.
- Only names, sizes and Git's own records are read. A second copy of a key means "same name and
  size on another disk", never a comparison of contents.
- A copy on another disk of the same PC is shown, but does not count as an online copy.
- A repository counts as online only if a remote is not a local path and no commit is missing from
  its remote branches, as of the last contact with that remote.
- Files that a repository ignores are not in its online copy: folders of them are listed.
- Caches, build output, games and installed programs are left out.
- Folders are read level by level within a time limit. What was not reached is listed as not checked.
- Filters named in a repository's own settings are not run.

## Plan
1. Tests on made-up folders and repositories, then the script.
2. `SKILL.md` and README.
3. Trial on a real PC, compared with a manual check; fix false alarms.
