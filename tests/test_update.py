import os
os.environ["LC_ALL"] = "it_IT.UTF-8"  # tests assert the Italian texts
"""`kursor update`: pulls from the git remote."""
import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from kursor import update


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


class Update(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        self.origin, self.work, self.clone = t / "origin", t / "work", t / "clone"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.work)], check=True,
                       capture_output=True)
        (self.work / "a.txt").write_text("1")
        git(self.work, "add", "."); git(self.work, "commit", "-qm", "prima"); git(self.work, "push", "-q", "origin", "HEAD:main")
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.clone)], check=True,
                       capture_output=True)

    def run_update(self, root):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = update.run_update(root, restart=False)
        return code, out.getvalue(), err.getvalue()

    def test_up_to_date_then_new_version(self):
        code, out, _ = self.run_update(self.clone)
        self.assertEqual((code, out.strip()), (0, "Kursor è già aggiornato."))
        (self.work / "a.txt").write_text("2")
        git(self.work, "commit", "-qam", "Nuovo tema rosa"); git(self.work, "push", "-q", "origin", "HEAD:main")
        code, out, _ = self.run_update(self.clone)
        self.assertEqual(code, 0)
        self.assertIn("Nuovo tema rosa", out)
        self.assertEqual((self.clone / "a.txt").read_text(), "2")

    def test_not_a_git_copy(self):
        code, _, err = self.run_update(Path(self.tmp.name))
        self.assertEqual(code, 1)
        self.assertIn("git clone", err)

    def test_diverged_copy_is_not_overwritten(self):
        (self.clone / "a.txt").write_text("mia modifica")
        git(self.clone, "commit", "-qam", "locale")
        (self.work / "a.txt").write_text("3")
        git(self.work, "commit", "-qam", "remoto"); git(self.work, "push", "-q", "origin", "HEAD:main")
        code, _, err = self.run_update(self.clone)
        self.assertEqual(code, 1)
        self.assertIn("non riuscito", err)
        self.assertEqual((self.clone / "a.txt").read_text(), "mia modifica")


if __name__ == "__main__":
    unittest.main()
