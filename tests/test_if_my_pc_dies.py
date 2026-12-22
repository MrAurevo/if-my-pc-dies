import os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "skills/if-my-pc-dies/scripts/if_my_pc_dies.py"
sys.path.insert(0, str(SCRIPT.parent))
import if_my_pc_dies as pc

ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, env=ENV)

def write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text, encoding="utf-8")

def make_repo(folder, commit=True):
    folder.mkdir(parents=True, exist_ok=True); git(folder, "init", "-q", "-b", "main")
    if commit: write(folder / "a.py"); git(folder, "add", "."); git(folder, "commit", "-qm", "one")
    return folder

def pretend_online(repo):
    """A remote with a web address whose main branch holds the current commit. Nothing is contacted."""
    git(repo, "remote", "add", "origin", "https://example.com/me/x.git"); git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")

class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(self.tmp.cleanup)
        self.root = Path(os.path.realpath(self.tmp.name)) / "disk"; self.home = self.root / "home"; self.home.mkdir(parents=True)

    def scan(self, synced=(), seconds=60, personal=("Documents",), drives=None):
        folders = {n: str(self.home / n) for n in personal}
        return pc.report([str(self.root)], home=str(self.home), personal=folders, synced=list(synced), drives=drives or {}, seconds=seconds)

    def names(self, rows): return sorted(Path(r["path"]).name for r in rows)

class Repos(Case):
    def test_without_remote_is_only_here(self):
        make_repo(self.root / "work/alone")
        self.assertEqual(self.names(self.scan()["only_here"]), ["alone"])

    def test_local_path_remote_is_not_online(self):
        repo = make_repo(self.root / "work/nas"); git(repo, "remote", "add", "origin", r"D:\copies\nas.git")
        self.assertEqual(self.names(self.scan()["only_here"]), ["nas"])

    def test_sent_repo_is_quiet(self):
        pretend_online(make_repo(self.root / "work/sent")); r = self.scan()
        self.assertEqual((r["only_here"], r["unsent"], r["online"]), ([], [], 1))

    def test_new_commit_change_and_stash_are_unsent(self):
        repo = make_repo(self.root / "work/late"); pretend_online(repo)
        write(repo / "a.py", "stashed"); git(repo, "stash")
        write(repo / "b.py"); git(repo, "add", "."); git(repo, "commit", "-qm", "two"); write(repo / "c.py")
        row, = self.scan()["unsent"]
        self.assertEqual((row["commits"], row["changed"], row["stashes"]), (1, 1, 1))

    def test_forgotten_branch_counts(self):
        repo = make_repo(self.root / "work/branch"); pretend_online(repo)
        git(repo, "checkout", "-qb", "idea"); write(repo / "b.py"); git(repo, "add", "."); git(repo, "commit", "-qm", "two"); git(repo, "checkout", "-q", "main")
        self.assertEqual(self.scan()["unsent"][0]["commits"], 1)

    def test_shallow_download_of_a_tag_is_not_work(self):
        source = make_repo(self.root / "Windows/source"); git(source, "tag", "v1")
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", "v1", source.as_uri(), str(self.root / "work/lib")], check=True, capture_output=True, env=ENV)
        git(self.root / "work/lib", "remote", "set-url", "origin", "https://example.com/you/lib.git")
        r = self.scan(); self.assertEqual((r["unsent"], r["only_here"], r["online"]), ([], [], 1))

    def test_worktree_does_not_repeat_the_commits(self):
        repo = make_repo(self.root / "work/main"); git(repo, "worktree", "add", "-q", "-b", "side", str(repo / ".worktrees/side"))
        self.assertEqual(self.names(self.scan()["only_here"]), ["main"])

    def test_ignored_folder_is_listed_but_not_caches_or_nested_repos(self):
        repo = make_repo(self.root / "work/big"); pretend_online(repo)
        write(repo / ".git/info/exclude", "private/\nnode_modules/\ninner/\n")
        write(repo / "private/deep/notes.md"); write(repo / "node_modules/x/index.js"); make_repo(repo / "inner")
        r = self.scan()
        self.assertEqual([(Path(g["path"]).name, g["files"]) for g in r["folders"] if g["ignored"]], [("private", 1)])
        self.assertEqual(self.names(r["only_here"]), ["inner"])

    def test_same_commit_on_another_disk_is_noted(self):
        repo = make_repo(self.root / "work/one"); subprocess.run(["git", "clone", "-q", str(repo), str(self.home / "two")], check=True, capture_output=True, env=ENV)
        rows = pc.other_disk_copies([dict(path=r"D:\one", head="abc"), dict(path=r"C:\two", head="abc"), dict(path=r"D:\three", head="def")], {"D:": {"disk": 1}, "C:": {"disk": 2}})
        self.assertEqual([r["also"] for r in rows], [r"C:\two", r"D:\one", None])

    def test_repo_filter_is_not_run(self):
        repo = make_repo(self.root / "work/trap"); mark = self.root / "ran.txt"
        write(repo / ".gitattributes", "*.py filter=bad\n"); git(repo, "add", "."); git(repo, "commit", "-qm", "two")
        git(repo, "config", "filter.bad.clean", f'echo ran > "{mark.as_posix()}"; cat'); time.sleep(0.05); write(repo / "a.py", "longer text")
        self.scan(); self.assertFalse(mark.exists())

class Keys(Case):
    def test_kinds(self):
        for n in ("sign/app.jks", "vault.kdbx", "sign/debug.keystore", "web/.env", "web/.env.example", "Mots de passe.txt", "password-tips.py"): write(self.root / "stuff" / n)
        write(self.home / ".ssh/id_work"); write(self.home / ".ssh/id_work.pub"); write(self.home / ".ssh/known_hosts")
        found = {Path(k["path"]).name: k["grave"] for k in self.scan()["keys"]}
        self.assertEqual(found, {"app.jks": True, "vault.kdbx": True, ".env": False, "Mots de passe.txt": True, "id_work": False})

    def test_look_alikes(self):
        write(self.root / "stuff/terminfo/p12"); write(self.root / "stuff/words/passwords.txt", "word\n" * 40_000)
        self.assertEqual(self.scan()["keys"], [])

    def test_key_sent_with_its_repo_is_left_out(self):
        repo = make_repo(self.root / "work/r", commit=False); write(repo / "demo.jks"); git(repo, "add", "."); git(repo, "commit", "-qm", "one"); pretend_online(repo); write(repo / "real.jks", "yy")
        self.assertEqual(self.names(self.scan()["keys"]), ["real.jks"])

    def test_copy_needs_another_disk_and_the_same_size(self):
        k = lambda p, size: dict(path=p, size=size)
        drives = {"C:": {"disk": 1}, "D:": {"disk": 2}, "E:": {"disk": 2}}
        rows = pc.key_copies([k(r"D:\a.jks", 5), k(r"C:\x\a.jks", 5), k(r"D:\b.jks", 5), k(r"E:\b.jks", 5), k(r"D:\c.jks", 5), k(r"C:\c.jks", 6)], drives)
        self.assertEqual([bool(r["also"]) for r in rows], [True, True, False, False, False, False])

    def test_never_opened(self):
        write(self.root / "stuff/app.jks", "TOP-SECRET-CONTENT")
        self.assertNotIn("TOP-SECRET", pc.render(self.scan()))

class Folders(Case):
    def test_documents_without_cloud(self):
        write(self.home / "Documents/lease.docx"); write(self.home / "Documents/Game/save.dat")
        g, = [g for g in self.scan()["folders"] if g["personal"]]
        self.assertEqual((g["path"], g["files"]), (str(self.home / "Documents"), 2))

    def test_synced_folder_is_linked_not_safe(self):
        write(self.home / "Documents/lease.docx"); write(self.home / "Documents/app.jks")
        r = self.scan(synced=[("Some Cloud", str(self.home / "Documents"))])
        self.assertEqual((r["folders"], r["keys"]), ([], []))
        self.assertIn("not checked online", pc.render(r))

    def test_loose_work_and_noise(self):
        write(self.root / "ideas/plan.md"); write(self.root / "SteamLibrary/steamapps/readme.md")
        write(self.root / "SomeApp/app.exe"); write(self.root / "SomeApp/core.dll"); write(self.root / "SomeApp/help/a.html"); write(self.root / "models/big.bin")
        self.assertEqual(self.names(self.scan()["folders"]), ["ideas"])

    def test_tools_and_packaged_output_are_noise(self):
        write(self.root / "msys64/share/a.py"); repo = make_repo(self.root / "work/r"); pretend_online(repo)
        write(repo / ".git/info/exclude", "dist-site/\nApp-dist/\n_internal/\n")
        for n in ("dist-site", "App-dist", "_internal"): write(repo / n / "a.html")
        self.assertEqual(self.scan()["folders"], [])

    def test_virtual_machine_counts(self):
        write(self.root / "VMs/Linux/disk.vhdx"); self.assertEqual(self.names(self.scan()["folders"]), ["VMs"])

    def test_one_huge_file_outranks_many_small_ones(self):
        self.assertGreater(pc.weight(dict(files=1, bytes=40e9)), pc.weight(dict(files=500, bytes=1e6)))

    def test_control_characters_do_not_reach_the_terminal(self):
        self.assertNotIn("\x1b", pc.clean("a\x1b[31mb"))

class Report(Case):
    def test_no_time_left_is_said(self):
        write(self.root / "ideas/plan.md"); r = self.scan(seconds=0)
        self.assertTrue(r["not_checked"]); self.assertIn("NOT CHECKED", pc.render(r))

    def test_reads_only(self):
        repo = make_repo(self.root / "work/alone"); write(self.home / "Documents/a.txt"); write(repo / "new.py")
        snap = lambda: {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in self.root.rglob("*")}
        before = snap(); pc.render(self.scan()); self.assertEqual(before, snap())

    def test_order_and_drive(self):
        write(self.root / "stuff/app.jks"); make_repo(self.root / "work/alone"); letter = str(self.root)[:2].upper()
        text = pc.render(self.scan(drives={letter: dict(disk=9, bus="USB", name="Stick")}))
        self.assertLess(text.index("app.jks"), text.index("alone")); self.assertIn("USB", text)

    def test_command_line(self):
        out = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "--json"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr); self.assertIn('"only_here"', out.stdout)

if __name__ == "__main__": unittest.main()
