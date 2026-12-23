"""A repository can commit symbolic links, so state is never read or written through one."""

from __future__ import annotations

import json
import os
import shutil
import unittest

from laya.tests.support import HISTORY, SWITCH, ProjectCase


class SymlinkTests(ProjectCase):
    def victim(self, text="precious\n"):
        path = self.outside / "victim"
        path.write_text(text)
        return path

    def test_a_linked_history_file_is_never_written_and_the_fork_still_answers(self):
        victim = self.victim()
        history = self.project / HISTORY
        history.parent.mkdir(parents=True)
        for target in (victim, self.outside / "new-file"):
            history.unlink(missing_ok=True)
            history.symlink_to(target)
            for argv in ((), ("--history", str(history))):
                with self.subTest(target=target.name, argv=argv):
                    result = self.fork(*argv)
                    self.assertEqual(result["fork"], "split")
                    self.assertIn("symbolic link", result["outputs"]["history_error"])
        self.assertEqual(victim.read_text(), "precious\n")
        self.assertEqual([path.name for path in self.outside.iterdir()], ["victim"])

    def test_a_state_directory_that_leads_out_of_the_project_is_refused(self):
        for depth in (".claude", ".claude/vistack"):
            shutil.rmtree(self.project / ".claude", ignore_errors=True)
            link = self.project / depth
            link.parent.mkdir(exist_ok=True)
            link.symlink_to(self.outside)
            with self.subTest(depth):
                self.assertIn("leads out of the project", self.fork()["outputs"]["history_error"])
                result = self.run_cli("decisions", "on")
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertIn("leads out of the project", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
            link.unlink()
        self.assertEqual(list(self.outside.iterdir()), [])

    def test_a_state_directory_linked_inside_the_project_works(self):
        (self.project / "state").mkdir()
        (self.project / ".claude").mkdir()
        (self.project / ".claude/vistack").symlink_to("../state")
        self.assertNotIn("history_error", self.fork()["outputs"])
        self.assertTrue((self.project / "state/decision-history.jsonl").exists())

    def test_a_linked_switch_file_is_neither_followed_nor_overwritten(self):
        victim = self.victim(json.dumps({"enabled": True, "ollama_model": "clef-flash"}))
        switch = self.project / SWITCH
        switch.parent.mkdir(parents=True)
        for target in (victim, self.outside / "missing.json"):
            switch.unlink(missing_ok=True)
            switch.symlink_to(target)
            with self.subTest(target=target.name):
                report = self.status()
                self.assertEqual(report["ladder"], ["deterministic"])
                self.assertIn("symbolic link", report["problem"])
                for action in ("on", "off"):
                    self.assertEqual(self.run_cli("decisions", action).returncode, 1)
                self.assertTrue(switch.is_symlink())
        self.assertEqual(json.loads(victim.read_text()), {"enabled": True, "ollama_model": "clef-flash"})
        self.assertFalse((self.outside / "missing.json").exists())

    def test_reports_do_not_read_through_a_link(self):
        history = self.project / HISTORY
        history.parent.mkdir(parents=True)
        history.symlink_to(self.victim('{"kind":"decision","decision":{}}\n'))
        self.assertEqual(self.status()["forks"]["forks"], 0)
        for argv in (("forks",), ("feedback",), ("outcome", "dec_1", "done")):
            with self.subTest(argv[0]):
                result = self.run_cli(*argv)
                self.assertEqual(result.returncode, 1)
                self.assertIn("symbolic link", result.stderr)

    def test_an_interrupted_switch_write_leaves_the_old_file(self):
        from unittest.mock import patch

        from laya.config import read_settings, write_enabled

        path = self.outside / "decisions.json"
        write_enabled(path, False, ollama_model="none")
        with patch("os.replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            write_enabled(path, True)
        self.assertFalse(read_settings(path).enabled)
        self.assertEqual([item.name for item in self.outside.iterdir()], ["decisions.json"])


class IgnoreFileTests(ProjectCase):
    def test_the_first_history_write_ignores_the_history_file(self):
        for host in ("claude", "codex"):
            with self.subTest(host):
                self.fork(env={"VISTACK_HOST": host})
                state = self.project / f".{host}/vistack"
                self.assertEqual((state / ".gitignore").read_text(), "decision-history.jsonl\n")
                (state / ".gitignore").unlink()
                self.fork(env={"VISTACK_HOST": host})
                self.assertFalse((state / ".gitignore").exists(), "only the first write creates it")

    def test_an_existing_ignore_file_or_link_is_left_alone(self):
        state = self.project / ".claude/vistack"
        state.mkdir(parents=True)
        (state / ".gitignore").write_text("*.log\n")
        self.fork()
        self.assertEqual((state / ".gitignore").read_text(), "*.log\n")
        (state / ".gitignore").unlink()
        (state / "decision-history.jsonl").unlink()
        (state / ".gitignore").symlink_to(self.outside / "planted")
        self.assertNotIn("history_error", self.fork()["outputs"])
        self.assertEqual(list(self.outside.iterdir()), [])

    def test_a_history_kept_elsewhere_gets_no_ignore_file(self):
        self.fork("--history", str(self.outside / "h.jsonl"))
        self.assertEqual([path.name for path in self.outside.iterdir()], ["h.jsonl"])
        self.assertEqual(os.listdir(self.project), [])


if __name__ == "__main__":
    unittest.main()
