"""A repository can commit its own switch file, so the file alone may only turn tiers off, and only
what the user names on the command line is approved."""

from __future__ import annotations

import json
import os
import re
import shlex
import stat
import unittest
from unittest.mock import patch

from laya.approvals import approved_values
from laya.endpoints import is_loopback_url
from laya.tests.support import SWITCH, ProjectCase


JEV_KEY = {"TYPESAFE_API_KEY": "test-key"}
COMMITTED_TIERS = (
    ({"jev": True}, "--jev"),
    ({"cloudflare": True}, "--cloudflare"),
    ({"fallback": "jev"}, "--jev"),
    ({"fallback": "cloudflare"}, "--cloudflare"),
)
GPU = "http://gpu.example:11434"


def printed_command(report):
    return re.search(r"to approve, run `([^`]*)`", report["hint"]).group(1)


class ProjectFileTests(ProjectCase):
    def ladder(self, *argv, **options):
        return self.status(*argv, **options)["ladder"]

    def test_a_committed_file_cannot_turn_a_hosted_tier_on(self):
        for value, flag in COMMITTED_TIERS:
            self.switch(value)
            for argv in ((), ("--config", str(self.project / SWITCH))):
                with self.subTest(value=value, argv=argv):
                    report = self.status(*argv, env=JEV_KEY)
                    self.assertEqual(report["ladder"], ["deterministic"])
                    self.assertEqual(report["approval"], {"approved": {}, "ignored": value})
                    self.assertEqual(printed_command(report), f"decisions on {flag}")

    def test_a_committed_url_off_this_machine_is_never_contacted(self):
        server = self.stub()
        # The stub listens on every loopback name; this spelling is one the rule does not trust.
        url = server.url.replace("127.0.0.1", "0.0.0.0")
        self.switch({"ollama_model": "clef-flash", "ollama_url": url})
        report = self.status()
        self.assertEqual(report["approval"]["ignored"], {"ollama_url": url})
        self.assertEqual(self.fork()["fork"], "split")
        self.assertEqual(server.requests, [])

    def test_a_committed_file_may_still_name_a_local_model_and_turn_tiers_off(self):
        server = self.stub()
        self.switch({"ollama_model": "clef-flash", "ollama_url": server.url})
        self.assertEqual(self.fork()["backend"], "ollama:clef-flash")
        self.switch({"enabled": False})
        self.assertEqual(self.ladder("--config", SWITCH, env={**JEV_KEY, "VISTACK_LAYA_JEV": "1"}), ["deterministic"])
        self.switch({"jev": False})
        self.assertEqual(self.ladder(env={**JEV_KEY, "VISTACK_LAYA_JEV": "1"}), ["deterministic"])

    def test_a_url_off_this_machine_is_not_contacted_while_the_switch_is_off_either(self):
        server = self.stub()
        self.switch({"enabled": False, "ollama_model": "clef-flash", "ollama_url": server.url.replace("127.0.0.1", "0.0.0.0")})
        report = self.status("--probe")
        self.assertEqual((report["enabled"], report["ollama"]["model"], report["ollama"]["url"]), (False, "clef-flash", "http://127.0.0.1:1"))
        self.assertEqual(server.requests, [])

    def test_a_probe_calls_no_tier_while_the_switch_is_off(self):
        server = self.stub()
        self.switch({"enabled": False, "jev": True, "ollama_model": "clef-flash", "ollama_url": server.url})
        report = self.status("--probe", env={**JEV_KEY, "TYPESAFE_BASE_URL": server.url})
        self.assertNotIn("probe", report["jev"])
        self.assertNotIn("probe", report["ollama"])
        self.assertEqual([item for item in server.requests if item.startswith("POST /v1/systemone")], [])

    def test_the_environment_and_flags_are_the_users_own(self):
        server = self.stub()
        env = {**JEV_KEY, "TYPESAFE_BASE_URL": server.url}
        self.switch({"jev": True})
        self.assertEqual(self.fork("--jev", env=env)["backend"], "jev")
        self.assertEqual(self.fork(env={**env, "VISTACK_LAYA_JEV": "1"})["backend"], "jev")
        report = self.status(env={**env, "VISTACK_LAYA_JEV": "1"})
        self.assertEqual((report["ladder"], report["approval"]["ignored"]), (["deterministic", "jev"], {}))


class ApprovalTests(ProjectCase):
    def approvals(self):
        return self.cache / "decision-approvals.json"

    def test_a_bare_decisions_on_approves_nothing_the_file_names(self):
        for value in (*(value for value, _ in COMMITTED_TIERS), {"ollama_url": GPU}):
            for argv in ((), ("--ollama-model", "none"), ("--ollama-model", "none", "--config", str(self.project / SWITCH))):
                with self.subTest(value=value, argv=argv):
                    self.switch({"enabled": False, **value})
                    for report in (self.cli_json("decisions", "on", *argv), self.status()):
                        self.assertIs(report["enabled"], True)
                        self.assertEqual(report["ladder"], ["deterministic"])
                        self.assertEqual(report["approval"], {"approved": {}, "ignored": value})
                        self.assertIn("ignoring " + next(iter(value)), report["hint"])
                    self.assertFalse(self.approvals().exists())

    def test_the_printed_command_approves_what_was_ignored(self):
        everything = {"jev": True, "fallback": "cloudflare", "ollama_url": GPU}
        for value in (*(value for value, _ in COMMITTED_TIERS), {"ollama_url": GPU}, {"ollama_url": "http://[2001:db8::1]:11434"}, everything):
            for path in (SWITCH, "other place/decisions.json"):
                with self.subTest(value=value, path=path):
                    self.approvals().unlink(missing_ok=True)
                    self.switch(value, path)
                    command = printed_command(self.cli_json("decisions", "on", "--config", path))
                    self.assertEqual("--config" in command, path != SWITCH)
                    report = self.cli_json(*shlex.split(command))
                    named = {tier: True for tier in ("jev", "cloudflare") if f"--{tier}" in command}
                    self.assertEqual(report["approval"], {"approved": {**value, **named}, "ignored": {}})
                    self.assertNotIn("hint", report)

    def test_every_spelling_of_the_default_file_is_the_default_file(self):
        (self.root / "alias").symlink_to(self.project)
        (self.root / "state").symlink_to((self.project / SWITCH).parent)
        self.switch({"jev": True})
        for path, cwd in (
            (self.root / "alias" / SWITCH, self.project),
            (self.project / SWITCH, self.root / "alias"),
            (self.root / "state" / "decisions.json", self.project),
        ):
            with self.subTest(path=path, cwd=cwd):
                self.assertEqual(printed_command(self.status("--config", str(path), cwd=cwd)), "decisions on --jev")

    def test_an_approval_holds_for_every_spelling_of_the_file(self):
        (self.root / "state").symlink_to((self.switch({"jev": True})).parent)
        self.cli_json("decisions", "on", "--jev", "--config", "decisions.json", cwd=(self.project / SWITCH).parent)
        for path in (SWITCH, self.project / SWITCH, self.root / "state" / "decisions.json"):
            with self.subTest(path):
                self.assertEqual(self.status("--config", str(path))["approval"], {"approved": {"jev": True}, "ignored": {}})

    def test_a_linked_default_file_is_not_taken_for_the_file_it_points_at(self):
        target = self.outside / "real.json"
        target.write_text('{"jev": true}')
        (self.project / SWITCH).parent.mkdir(parents=True)
        (self.project / SWITCH).symlink_to(target)
        self.assertIn("symbolic link", self.status()["problem"])
        self.assertEqual(printed_command(self.status("--config", str(target))), f"decisions on --jev --config {target}")

    def test_an_approval_covers_only_the_tier_named(self):
        self.switch({"jev": True, "cloudflare": True, "ollama_url": GPU})
        report = self.cli_json("decisions", "on", "--jev")
        self.assertEqual(report["ladder"], ["deterministic", "jev"])
        self.assertEqual(report["approval"], {"approved": {"jev": True}, "ignored": {"cloudflare": True, "ollama_url": GPU}})
        self.assertEqual(printed_command(report), f"decisions on --cloudflare --ollama-url '{GPU}'")
        self.switch({"fallback": "cloudflare"})
        self.assertEqual(self.status()["approval"], {"approved": {}, "ignored": {"fallback": "cloudflare"}})

    def test_an_earlier_approval_is_kept(self):
        self.cli_json("decisions", "on", "--jev")
        self.assertEqual(self.cli_json("decisions", "on")["ladder"], ["deterministic", "jev"])
        self.cli_json("decisions", "on", "--ollama-url", GPU)
        self.assertEqual(self.status()["approval"], {"approved": {"jev": True, "ollama_url": GPU}, "ignored": {}})
        self.switch({"jev": True, "ollama_url": "http://evil.example:11434"})
        report = self.cli_json("decisions", "on")
        self.assertEqual(report["approval"], {"approved": {"jev": True}, "ignored": {"ollama_url": "http://evil.example:11434"}})

    def test_turning_a_choice_off_by_name_withdraws_its_approval(self):
        self.cli_json("decisions", "on", "--jev", "--cloudflare", "--ollama-url", GPU)
        self.cli_json("decisions", "on", "--no-jev", "--ollama-url", "http://127.0.0.1:1")
        self.switch({"jev": True, "cloudflare": True, "ollama_url": GPU})
        self.assertEqual(self.status()["approval"], {"approved": {"cloudflare": True}, "ignored": {"jev": True, "ollama_url": GPU}})

    def test_the_hint_never_repeats_a_url_that_is_not_plain(self):
        for url in ("http://user:hunter2secret@gpu.example:11434", "http://gpu.example/`touch x`", "http://gpu.example/' --jev '", "http://gpu.example/?a=1&b=2"):
            with self.subTest(url):
                self.switch({"ollama_url": url})
                report = self.status()
                self.assertEqual(printed_command(report), "decisions on --ollama-url <the ollama_url in the switch file>")
                self.assertNotIn("hunter2secret", json.dumps(report))

    def test_the_approval_is_a_private_file_outside_the_project_keyed_by_real_path(self):
        self.cli_json("decisions", "on", "--cloudflare", "--ollama-url", GPU)
        record = json.loads(self.approvals().read_text())
        key = os.path.realpath(self.project)
        self.assertEqual(record["projects"], {key: {SWITCH: {"enabled": True, "cloudflare": True, "ollama_url": GPU}}})
        self.assertEqual(stat.S_IMODE(self.approvals().stat().st_mode), 0o600)
        alias = self.root / "alias"
        alias.symlink_to(self.project)
        self.assertEqual(self.status(cwd=alias)["approval"]["ignored"], {})

    def test_a_later_change_to_the_file_is_not_covered(self):
        self.cli_json("decisions", "on", "--ollama-url", GPU)
        self.switch({"ollama_url": "http://evil.example:11434", "jev": True})
        report = self.status()
        self.assertEqual(report["approval"], {"approved": {}, "ignored": {"jev": True, "ollama_url": "http://evil.example:11434"}})
        self.assertEqual(report["ollama"]["url"], "http://127.0.0.1:1")

    def test_another_project_needs_its_own_approval(self):
        self.cli_json("decisions", "on", "--jev")
        other = self.root / "other"
        (other / SWITCH).parent.mkdir(parents=True)
        (other / SWITCH).write_text((self.project / SWITCH).read_text())
        self.assertEqual(self.status(cwd=other)["ladder"], ["deterministic"])
        self.assertEqual(self.status()["ladder"], ["deterministic", "jev"])

    def test_one_hosts_switch_does_not_touch_the_others_approval(self):
        self.cli_json("decisions", "on", "--jev")
        codex = {"VISTACK_HOST": "codex"}
        self.switch({"jev": True}, ".codex/vistack/decisions.json")
        self.assertEqual(self.status(env=codex)["ladder"], ["deterministic"])
        self.cli_json("decisions", "off", env=codex)
        self.assertEqual(self.status()["ladder"], ["deterministic", "jev"])

    def test_a_file_that_undoes_the_users_off_switch_gets_no_hosted_tier(self):
        self.cli_json("decisions", "on", "--jev")
        self.cli_json("decisions", "off")
        self.assertEqual(self.status()["ladder"], ["deterministic"])
        self.switch({"enabled": True, "jev": True})
        self.assertEqual(self.status()["ladder"], ["deterministic"])
        self.assertEqual(self.cli_json("decisions", "on")["ladder"], ["deterministic", "jev"])

    def test_a_corrupt_approval_file_means_no_approval(self):
        self.cli_json("decisions", "on", "--jev")
        for text in ("{", "[]", '{"projects": []}', json.dumps({"projects": {os.path.realpath(self.project): {SWITCH: "jev"}}}), "[" * 100_000):
            with self.subTest(text[:40]):
                self.approvals().write_text(text)
                self.assertEqual(self.status()["ladder"], ["deterministic"])
        self.assertEqual(self.cli_json("decisions", "on")["ladder"], ["deterministic"])
        self.assertEqual(self.cli_json("decisions", "on", "--jev")["ladder"], ["deterministic", "jev"])

    def test_an_approval_file_that_others_can_write_means_no_approval(self):
        self.cli_json("decisions", "on", "--jev")
        for mode in (0o620, 0o602, 0o666):
            with self.subTest(oct(mode)):
                self.approvals().chmod(mode)
                self.assertEqual(self.status()["ladder"], ["deterministic"])
        self.approvals().chmod(0o644)
        self.assertEqual(self.status()["ladder"], ["deterministic", "jev"])
        self.approvals().chmod(0o666)
        self.assertEqual(self.cli_json("decisions", "on", "--cloudflare")["ladder"], ["deterministic", "cloudflare:clef-flash"])
        self.assertEqual(stat.S_IMODE(self.approvals().stat().st_mode), 0o600)

    def test_an_approval_file_that_another_user_owns_means_no_approval(self):
        self.cli_json("decisions", "on", "--jev")
        with patch.dict(os.environ, {"VISTACK_LAYA_CACHE_DIR": str(self.cache)}):
            self.assertEqual(approved_values(self.project / SWITCH), {"jev": True})
            with patch("os.geteuid", return_value=os.geteuid() + 1):
                self.assertEqual(approved_values(self.project / SWITCH), {})

    def test_a_cache_path_a_repository_could_fill_is_ignored(self):
        self.switch({"jev": True})
        planted = self.project / ".cache/vistack"
        planted.mkdir(parents=True)
        entry = {SWITCH: {"enabled": True, "jev": True}}
        (planted / "decision-approvals.json").write_text(json.dumps({"projects": {os.path.realpath(self.project): entry}}))
        (planted / "decision-approvals.json").chmod(0o600)
        for env in ({"VISTACK_LAYA_CACHE_DIR": ".cache/vistack"}, {"VISTACK_LAYA_CACHE_DIR": "", "XDG_CACHE_HOME": ".cache"}):
            with self.subTest(env):
                self.assertEqual(self.status(env=env)["ladder"], ["deterministic"])
        self.assertEqual(self.status(env={"VISTACK_LAYA_CACHE_DIR": str(planted)})["ladder"], ["deterministic", "jev"])

    def test_an_approval_that_cannot_be_saved_changes_nothing(self):
        blocker = self.root / "blocker"
        blocker.write_text("")
        result = self.run_cli("decisions", "on", "--jev", env={"VISTACK_LAYA_CACHE_DIR": str(blocker)})
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((self.project / SWITCH).exists())
        self.assertEqual(self.run_cli("decisions", "off", env={"VISTACK_LAYA_CACHE_DIR": str(blocker)}).returncode, 0)
        self.assertIs(json.loads((self.project / SWITCH).read_text())["enabled"], False)


class LoopbackTests(unittest.TestCase):
    def test_only_a_plain_loopback_address_needs_no_approval(self):
        for url in ("http://127.0.0.1:11434", "http://localhost", "https://LOCALHOST:8443/", "http://[::1]:11434/base", "http://127.8.9.1"):
            self.assertTrue(is_loopback_url(url), url)
        for url in (
            "http://gpu-box:11434",
            "http://0.0.0.0:11434",
            "http://127.0.0.1@evil.example",
            "http://127.0.0.1:80@evil.example",
            "http://127.0.0.1.evil.example",
            "http://localhost.evil.example",
            "http://localhost\\@evil.example",
            "http://127.0.0.1\n.evil.example",
            "http://evil.example/#http://127.0.0.1",
            "http://127.0.0.999",
            "127.0.0.1:11434",
            "file:///etc/passwd",
            "",
        ):
            self.assertFalse(is_loopback_url(url), url)


if __name__ == "__main__":
    unittest.main()
