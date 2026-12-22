#!/usr/bin/env python3
"""List what exists only on this Windows PC. Read-only: names, sizes and Git records, never contents."""
import argparse, ctypes, json, os, re, subprocess, sys, time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SYSTEM = {"windows", "windows.old", "program files", "program files (x86)", "programdata", "users", "recovery", "perflogs", "msocache", "onedrivetemp", "$windows.~bt", "$winreagent"}
# Made again by a tool, or downloaded again by a launcher.
SKIP = {"node_modules", ".venv", "venv", "__pycache__", "site-packages", "target", "build", "dist", "obj", ".git", ".svn", ".gradle", ".nuget", ".cargo", ".rustup", ".npm", ".pnpm-store", ".yarn", ".cache", "cache",
        "caches", ".next", ".nuxt", ".vs", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", "coverage", "tmp", "temp", ".tmp", "logs", "appdata", "deriveddatacache", "intermediate", "$recycle.bin", "system volume information",
        "_internal", ".deps", "msys64", "msys32", "cygwin64", "cygwin", "miniconda3", "anaconda3", "steamapps", "steamlibrary", "epicgames", "epic games", "xboxgames", "gog games", "riot games"}
MADE = set("doc docx odt rtf pdf txt md tex xls xlsx ods csv ppt pptx odp one jpg jpeg png gif webp heic raw cr2 nef psd ai svg xcf kra blend fbx obj uasset umap max skp stl step dwg mp3 wav flac flp als mp4 mov mkv avi prproj aep drp srt "
           "py ps1 bat cmd sh js mjs ts tsx jsx vue rs go c h cpp hpp cs java kt swift rb php lua sql ipynb r css scss html sln csproj db sqlite eml pst vhd vhdx vmdk vdi qcow2".split())
GRAVE = {"jks", "keystore", "p12", "pfx", "kdbx", "kdb"}
PASSWORDS = re.compile(r"(?i)mots?[ _-]*de[ _-]*passe|\bmdp\b|passwords?|recovery[ _-]*(codes?|keys?)|codes?[ _-]*de[ _-]*(secours|r[ée]cup)|seed[ _-]*phrase")
TEXTS = {"txt", "doc", "docx", "odt", "rtf", "pdf", "xls", "xlsx", "ods", "csv", "md"}
skipped = lambda low: low in SKIP or low.startswith("dist-") or low.endswith("-dist")
norm = lambda p: os.path.normcase(os.path.normpath(p))
letter = lambda p: os.path.splitdrive(p)[0].upper()

def clean(text): return re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "?", str(text))

def key_kind(folder, name, size, names, in_repo):
    """True: cannot be replaced. False: can be made again, with some work. None: not a key."""
    low = name.lower(); ext = os.path.splitext(low)[1][1:]; where = os.path.basename(folder).lower()
    if ext in GRAVE: return None if low.startswith("debug.") else True
    if low == "wallet.dat" or (where == "private-keys-v1.d" and ext == "key"): return True
    if not in_repo and ext in TEXTS and PASSWORDS.search(low): return None if ext in ("txt", "csv", "md") and size > 100_000 else True   # a word list
    if ext == "ppk" or (where == ".ssh" and (ext == "pem" or (low.startswith("id_") and ext != "pub") or low + ".pub" in names)): return False
    if (low == ".env" or low.startswith(".env.")) and not re.search(r"example|sample|template|dist|test", low): return False
    return None

class Walk:
    """Read folders level by level, so that a time limit cuts the deepest ones first."""
    def __init__(self, roots, home, personal, synced, deadline):
        self.roots, self.home, self.deadline = roots, norm(home), deadline
        self.stop = {norm(r) for r in roots} | {norm(p) for _, p in synced}
        self.personal = {norm(p): p for p in personal.values()}
        self.repos, self.keys, self.stats, self.groups, self.cut, self.denied = [], [], [], {}, [], 0
        with ThreadPoolExecutor(max(1, len(roots))) as pool: list(pool.map(self.root, roots))

    def root(self, root):
        # An entry: folder, depth, repository it belongs to, group it is reported in, are loose files counted
        queue = deque([(root, 0, None, root, True)])
        while queue:
            if time.monotonic() >= self.deadline: self.cut += [q[0] for q in queue]; return
            self.folder(queue, *queue.popleft())

    def folder(self, queue, path, depth, repo, group, loose):
        try:
            with os.scandir(path) as found: entries = list(found)
        except OSError: self.denied += 1; return
        names = {e.name.lower() for e in entries}; at_home = norm(path) == self.home
        if ".git" in names: repo = path; self.repos.append(path)
        mine = norm(path) in self.personal
        if mine: group, loose = self.personal[norm(path)], True
        is_personal = norm(group) in self.personal
        exts = {n.rsplit(".", 1)[-1] for n in names}
        if not repo and not is_personal and depth and {"exe", "dll"} <= exts: return           # an installed program
        files = made = size = 0
        for e in entries:
            try:
                info = e.stat(follow_symlinks=False)
                if e.is_symlink() or (getattr(info, "st_file_attributes", 0) & 0x400 and e.is_dir()): continue   # links and junctions
                if e.is_dir(follow_symlinks=False):
                    low = e.name.lower()
                    if skipped(low) or norm(e.path) in self.stop or (depth == 0 and not at_home and (low in SYSTEM or low.startswith("found."))): continue
                    own = depth == 0 or at_home
                    queue.append((e.path, depth + 1, repo, e.path if own else group, (low == ".claude" or not low.startswith(".")) if at_home else loose))
                    continue
            except OSError: continue
            files += 1; size += info.st_size; made += e.name.lower().rsplit(".", 1)[-1] in MADE and not e.name.startswith("~$")
            grave = key_kind(path, e.name, info.st_size, names, bool(repo))
            if grave is not None: self.keys.append(dict(path=e.path, size=info.st_size, grave=grave, repo=repo))
        if repo: self.stats.append((path, repo, made, size))
        elif loose and (files if is_personal else made):
            old = self.groups.get(group, (0, 0)); self.groups[group] = (old[0] + (files if is_personal else made), old[1] + size)

def git(folder, *args, env=None):
    try: r = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", folder, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired): return None
    return r.stdout.strip("\r\n") if r.returncode == 0 else None

def no_filters(top):
    """`git status` can run programs named in the repository's own settings. Switch those off."""
    names = {line.rsplit(".", 1)[0] for scope in ("--local", "--worktree") for line in (git(top, "config", scope, "--includes", "--name-only", "--get-regexp", r"^filter\..*\.(clean|smudge|process)$") or "").splitlines()}
    pairs = [(f"{n}.{key}", value) for n in sorted(names) for key, value in (("clean", ""), ("smudge", ""), ("process", ""), ("required", "false"))]
    env = dict(os.environ, GIT_CONFIG_COUNT=str(len(pairs)))
    for i, (key, value) in enumerate(pairs): env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = key, value
    return env

def is_web(url): return bool(re.match(r"(?i)(https?|ssh|git)://", url) or re.match(r"[\w.-]+@[\w.-]+:", url) or re.match(r"[\w.-]{2,}:(?![\\/])", url))

def repo_state(top, known, deadline):
    row = dict(path=top, commits=0, changed=0, stashes=0, head=None, state="unread", ignored=[])
    if time.monotonic() >= deadline: return row
    status = git(top, "status", "--porcelain", "-z", "--ignore-submodules=all", env=no_filters(top))
    if status is None: return row
    parts, skip = [], False
    for item in status.split("\0"):                                       # a rename is followed by its old name
        if skip: skip = False; continue
        skip = item[:1] in "RC" and bool(item)
        if item and not (item.startswith("??") and item.endswith("/") and norm(os.path.join(top, item[3:])) in known): parts.append(item)
    row["changed"], row["head"] = len(parts), git(top, "rev-parse", "-q", "--verify", "HEAD")
    row["ignored"] = [norm(os.path.join(top, p)) for p in (git(top, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z") or "").split("\0") if p.endswith("/")]
    where, common = (git(top, "rev-parse", a) for a in ("--git-dir", "--git-common-dir"))
    row["state"] = "online"
    if where and common and norm(os.path.join(top, where)) != norm(os.path.join(top, common)): return row      # a worktree: its main folder has the commits
    row["stashes"] = len((git(top, "stash", "list") or "").splitlines())
    remotes = (git(top, "remote") or "").splitlines()
    web = [r for r in remotes if is_web(git(top, "remote", "get-url", r) or "")]
    branches = git(top, "for-each-ref", "--count=1", "refs/heads")
    downloaded = web and not branches and git(top, "rev-parse", "--is-shallow-repository") == "true"
    sent = any(git(top, "for-each-ref", "--count=1", f"refs/remotes/{r}") for r in web)
    if not row["head"] and not branches: row["state"] = "only_here" if row["changed"] and not web else "online"; return row
    if downloaded: return row
    count = git(top, "rev-list", "--count", "HEAD", "--branches", *(["--not"] + [f"--remotes={r}" for r in web] if sent else [])) if row["head"] else git(top, "rev-list", "--count", "--branches")
    if count is None: row["state"] = "unread"; return row
    row["commits"] = int(count)
    if not sent: row["state"] = "only_here"
    return row

def weight(f): return f["files"] + f["bytes"] / 2e7                    # 1 GB weighs as much as 50 files

def disk(path, drives): return (drives.get(letter(path)) or {}).get("disk")

def other_disk(rows, drives, same):
    """Add to each row the path of an equal one that sits on another physical disk."""
    for r in rows:
        mine = disk(r["path"], drives)
        r["also"] = next((o["path"] for o in rows if same(r) and same(o) == same(r) and None not in (mine, disk(o["path"], drives)) and disk(o["path"], drives) != mine), None)
    return rows

def key_copies(rows, drives): return other_disk(rows, drives, lambda r: (os.path.basename(r["path"]).lower(), r["size"]))
def other_disk_copies(rows, drives): return other_disk(rows, drives, lambda r: r["head"])

def tracked(repo, paths):
    """Those of the paths that the repository keeps, so that travel with it."""
    out = git(repo, "ls-files", "-z", "--", *[os.path.relpath(p, repo).replace("\\", "/") for p in paths[:200]])
    return {norm(os.path.join(repo, p)) for p in (out or "").split("\0") if p}

def report(roots, home, personal, synced, drives, seconds=60):
    start = time.monotonic(); synced = [(n, p) for n, p in synced if os.path.isdir(p)]
    walk = Walk(roots, home, personal, synced, start + seconds * 0.6)
    known = {norm(r) for r in walk.repos}
    with ThreadPoolExecutor(4) as pool: states = list(pool.map(lambda r: repo_state(r, known, start + seconds), walk.repos))
    ignored, totals = {i for s in states for i in s["ignored"] if i not in known}, Counter()
    sizes, names = Counter(), {}
    for path, repo, made, size in walk.stats:
        at, end = path, norm(repo)
        while norm(at) != end and norm(at) not in ignored: at = os.path.dirname(at)
        if norm(at) in ignored and norm(at) != end: totals[norm(at)] += made; sizes[norm(at)] += size; names[norm(at)] = at
    folders = [dict(path=g, files=n, bytes=b, personal=norm(g) in walk.personal, ignored=False) for g, (n, b) in walk.groups.items()]
    folders += [dict(path=names[g], files=n, bytes=sizes[g], personal=False, ignored=True) for g, n in totals.items() if n]
    by_repo = {}
    for k in walk.keys:
        if k["repo"]: by_repo.setdefault(k["repo"], []).append(k["path"])
    kept = set().union(*(tracked(r, p) for r, p in by_repo.items())) if by_repo else set()
    keys = key_copies([dict(path=k["path"], size=k["size"], grave=k["grave"]) for k in walk.keys if norm(k["path"]) not in kept], drives)
    other_disk_copies(states, drives)
    def rows(state): return [{k: v for k, v in s.items() if k not in ("ignored", "state")} for s in states if s["state"] == state]
    unsent = [r for r in rows("online") if r["commits"] or r["changed"] or r["stashes"]]
    tops = Counter(os.path.join(*Path(p).parts[:3]) for p in walk.cut)
    missed = [f"{p}  ({n} folders not reached in time)" for p, n in tops.most_common()] + [f"{r['path']}  (Git could not read it, or no time left)" for r in rows("unread")]
    if walk.denied: missed.append(f"{walk.denied} folder(s) refused access")
    return dict(keys=sorted(keys, key=lambda k: (bool(k["also"]), not k["grave"], k["path"])), only_here=sorted(rows("only_here"), key=lambda r: (bool(r["also"]), -r["commits"])),
                folders=sorted(folders, key=lambda f: (f["ignored"], not f["personal"], -weight(f))), unsent=sorted(unsent, key=lambda r: -(r["commits"] * 100 + r["changed"] + r["stashes"])),
                synced=[dict(name=n, path=p) for n, p in synced], online=len(rows("online")), not_checked=missed, drives=drives, seconds=round(time.monotonic() - start))

def render(r, limit=12):
    out = [f"IF THIS PC DIED TONIGHT   ({r['seconds']} s, read-only: names and sizes, nothing opened)"]
    def tag(path):
        d = r["drives"].get(letter(path)) or {}
        return f"[{letter(path)}{' ' + str(d['bus']) if d.get('bus') else ''}]"
    many = lambda n, word: f"{n:,} {word}{'' if n == 1 else 'es' if word.endswith('sh') else 's'}"
    big = lambda b: f"{b / 1e9:.1f} GB" if b >= 1e8 else f"{b / 1e6:.1f} MB"
    def section(title, rows, line, most=limit):
        if not rows: return
        out.append(f"\n{title} ({len(rows)})"); out.extend("  " + clean(line(x)) for x in rows[:most])
        if len(rows) > most: out.append(f"  ... {len(rows) - most} more: --all")
    def repo(x):
        parts = [many(x[k], w) for k, w in (("commits", "commit"), ("changed", "changed file"), ("stashes", "stash")) if x[k]]
        return f"{tag(x['path'])} {x['path']}  {', '.join(parts)}" + (f"  (same commit on another disk: {x['also']})" if x["also"] else "")
    folder = lambda x: f"{tag(x['path'])} {x['path']}  {many(x['files'], 'file')}, {big(x['bytes'])}"
    alone = [k for k in r["keys"] if not k["also"]]; name = lambda k: f"{tag(k['path'])} {k['path']}"
    section("KEYS AND PASSWORD FILES, NO OTHER COPY FOUND", [k for k in alone if k["grave"]], name, 30)
    section("GIT PROJECTS NEVER SENT ONLINE", r["only_here"], repo, 30)
    section("PERSONAL FOLDERS OUTSIDE ANY CLOUD FOLDER", [f for f in r["folders"] if f["personal"]], folder)
    section("OTHER FOLDERS WITH WORK, NO GIT (some may be downloads)", [f for f in r["folders"] if not f["personal"] and not f["ignored"]], folder)
    section("FOLDERS THAT GIT PROJECTS IGNORE, so not in their online copy", [f for f in r["folders"] if f["ignored"]], folder)
    section("ONLINE, BUT WITH WORK NOT SENT", r["unsent"], repo)
    section("KEYS THAT CAN BE MADE AGAIN, NO OTHER COPY FOUND", [k for k in alone if not k["grave"]], name, 6)
    section("KEYS WITH A FILE OF THE SAME NAME AND SIZE ON ANOTHER DISK OF THIS PC (contents not compared)", [k for k in r["keys"] if k["also"]], lambda k: f"{name(k)}  =  {k['also']}", 6)
    section("LINKED TO A CLOUD, not checked online", r["synced"], lambda s: f"{s['name']}: {s['path']}")
    if r["online"]: out.append(f"\nGIT PROJECTS WITH AN ONLINE COPY: {r['online']} (as of their last contact with it)")
    section("NOT CHECKED", r["not_checked"], str)
    disks = {}
    for l, d in r["drives"].items(): disks.setdefault(d.get("disk"), []).append((l, d))
    section("DISKS", [v for k, v in disks.items() if k is not None], lambda v: f"{' '.join(l for l, _ in v)}  {v[0][1].get('bus') or ''} {v[0][1].get('name') or ''}")
    out.append("\nLIMITS\n  \"No other copy found\" is not \"no copy\": zips, Git bundles, unplugged drives, phones and websites are not seen.\n"
               "  Left out: AppData (browser data, many game saves), other Windows accounts, games, programs, caches, build folders.")
    return "\n".join(out)

def shell_folders():
    import winreg
    ids = {"Documents": "Personal", "Desktop": "Desktop", "Pictures": "My Pictures", "Videos": "My Video", "Music": "My Music", "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "Saved Games": "{4C5C32FF-BB9D-43B0-B5B4-2D72E54EAAA4}"}
    found = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
        for name, value in ids.items():
            try: found[name] = os.path.expandvars(winreg.QueryValueEx(key, value)[0])
            except OSError: found[name] = str(Path.home() / name)
    return found

def cloud_folders():
    """Folders that OneDrive, Dropbox, Proton Drive, iCloud and others told Windows they keep in sync."""
    import winreg
    found = {norm(v): ("OneDrive", v) for k, v in os.environ.items() if k.upper().startswith("ONEDRIVE") and v}
    def children(key):
        i = 0
        while True:
            try: yield winreg.EnumKey(key, i)
            except OSError: return
            i += 1
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\SyncRootManager") as top:
            for name in children(top):
                try:
                    with winreg.OpenKey(top, name + r"\UserSyncRoots") as key:
                        for i in range(winreg.QueryInfoKey(key)[1]): path = str(winreg.EnumValue(key, i)[1]); found.setdefault(norm(path), (name.split("!")[0], path))
                except OSError: continue
    except OSError: pass
    try:
        info = json.loads((Path(os.environ["LOCALAPPDATA"]) / "Dropbox/info.json").read_text(encoding="utf-8"))
        for account in info.values(): found.setdefault(norm(account["path"]), ("Dropbox", account["path"]))
    except (OSError, KeyError, ValueError, AttributeError, TypeError): pass
    return list(found.values())

def find_drives():
    """Letters of the disks to read, those left out and why, and which physical disk each one is on."""
    kernel = ctypes.windll.kernel32; mask, read, left = kernel.GetLogicalDrives(), [], []
    for i in range(26):
        if not mask >> i & 1: continue
        l = chr(65 + i) + ":"; kind = kernel.GetDriveTypeW(l + "\\"); label = ctypes.create_unicode_buffer(261)
        if kind == 4: left.append(f"{l}  (network drive)"); continue
        if kind not in (2, 3) or not kernel.GetVolumeInformationW(l + "\\", label, 261, None, None, None, None, 0): continue
        if label.value == "Google Drive": left.append(f"{l}  (Google Drive)")
        else: read.append(l)
    details = {l: {} for l in read}
    script = "Get-Partition | ? DriveLetter | % { $d = $_ | Get-Disk; [pscustomobject]@{l=\"$($_.DriveLetter):\"; disk=$d.Number; bus=\"$($d.BusType)\"; name=$d.FriendlyName} } | ConvertTo-Json -Compress"
    try:
        rows = json.loads(subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL).stdout)
        for d in rows if isinstance(rows, list) else [rows]:
            if d["l"] in details: details[d["l"]] = {k: d[k] for k in ("disk", "bus", "name")}
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError): pass
    return details, left

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", action="append", help="look only in this folder or disk (can be repeated)")
    cli.add_argument("--seconds", type=lambda n: max(5, min(int(n), 1800)), default=60, help="time limit")
    cli.add_argument("--all", action="store_true", help="do not shorten the lists")
    cli.add_argument("--json", action="store_true")
    o = cli.parse_args()
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if os.name != "nt": sys.exit("Windows only for now.")
    home = str(Path.home()); drives, left = find_drives()
    roots = [os.path.abspath(r + "\\" if re.fullmatch(r"[A-Za-z]:", r) else r) for r in o.root or []]
    for r in roots:
        if not os.path.isdir(r): sys.exit(f"Not a folder: {r}")
    if not roots: roots = [home] + [l + "\\" for l in drives]
    r = report(roots, home, shell_folders(), cloud_folders(), drives, o.seconds)
    if not o.root: r["not_checked"] += left
    print(json.dumps(r, ensure_ascii=False, indent=1) if o.json else render(r, 10 ** 6 if o.all else 12))

if __name__ == "__main__": main()
