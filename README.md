# if-my-pc-dies

**If your PC died tonight, what would you lose?** Find out while it still works.

An agent skill for Claude Code, Codex and other agents that read `SKILL.md`. Ask *"what would I
lose if my PC died?"*: it lists what has no other copy, worst first, then helps you save one
thing at a time.

```text
KEYS AND PASSWORD FILES, NO OTHER COPY FOUND (1)                (made-up example)
  [D: USB] D:\apps\signing\my-app.jks
GIT PROJECTS NEVER SENT ONLINE (2)
  [D: USB] D:\apps\recipe-box  84 commits, 3 changed files
PERSONAL FOLDERS OUTSIDE ANY CLOUD FOLDER (1)
  [C: NVMe] C:\Users\sam\Documents  1,204 files, 4.1 GB
```

## Why

- **The whole PC, not just Git.** Keys, unsent projects, folders that Git ignores, documents,
  and which disk each one is on.
- **Changes nothing.** The script reads names, sizes and Git records. It never opens your files.
  Your agent is told to ask before each copy.
- **Honest.** It says "no other copy found", never "lost", and lists what it could not check.
- **Local.** No dependency, no administrator rights, and the script sends nothing. Your agent does
  read the output, which includes file and folder names, and handles it under its own privacy terms.

## Install

Needs Windows 10/11, Python 3.10+ and Git. Claude Code:

```text
/plugin marketplace add MrAurevo/if-my-pc-dies
/plugin install if-my-pc-dies@if-my-pc-dies
```

Other agents: copy `skills/if-my-pc-dies` into your agent's skills folder.

Without an agent:

```powershell
python skills\if-my-pc-dies\scripts\if_my_pc_dies.py
```

## Limits

- So far only tried on one Windows 11 PC.
- Zips, Git bundles, unplugged drives, phones and websites are not seen.
- Cloud folders are listed as linked. What really reached the cloud is not checked.
- AppData (browser data, many game saves), other Windows accounts and single files that Git
  ignores are left out, except keys.
- It is not a backup tool: it tells you what needs one.

How it decides: [docs/design.md](docs/design.md). Tests: `python tests/test_if_my_pc_dies.py`. License: MIT.

## Disclaimer

> [!IMPORTANT]
> **Provided as is, without warranty of any kind.** You use it at your own risk. To the extent permitted by law, the author is not liable for any damage or loss of data.
>
> **The only official source is [this repository](https://github.com/MrAurevo/if-my-pc-dies).** The author is not responsible for copies, modified versions or downloads offered anywhere else.
