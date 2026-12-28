import contextlib
import importlib.util
import io
import plistlib
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), str(ROOT / "scripts" / (name + ".py")))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SenderTests(unittest.TestCase):
    def setUp(self):
        self.sender = load("mic-share-send")

    def run_sender(self, source):
        listing = subprocess.CompletedProcess([], 0, stdout="7\tcard.Mic1\tPipeWire\n8\tcard.Mic2\tPipeWire\n")
        with mock.patch.object(sys, "argv", ["send", "--source", source]), \
                mock.patch.object(self.sender.subprocess, "run", return_value=listing), \
                mock.patch.object(self.sender.os, "dup2"), \
                mock.patch.object(self.sender.os, "execvp") as execvp, \
                contextlib.redirect_stderr(io.StringIO()):
            return self.sender.main(), execvp

    def test_missing_source_never_records(self):
        for source in ("card.Mic3", "card.Mic"):
            code, execvp = self.run_sender(source)
            self.assertEqual(code, 1)
            execvp.assert_not_called()

    def test_records_only_the_named_source_without_fallback(self):
        _, execvp = self.run_sender("card.Mic2")
        argv = execvp.call_args[0][1]
        self.assertEqual(argv[argv.index("--target") + 1], "card.Mic2")
        self.assertIn("node.dont-fallback=true", argv[argv.index("-P") + 1])


@unittest.skipIf(sys.platform == "win32", "POSIX receivers")
class ReceiverTests(unittest.TestCase):
    def test_ssh_is_strict_and_noninteractive(self):
        base = ["receive", "--host", "user@host.example", "--identity", "/key", "--known-hosts", "/known"]
        linux, mac = load("mic-share-receive-linux"), load("mic-share-receive-macos")
        with mock.patch.object(sys, "argv", base):
            commands = [linux.ssh_argv(linux.parse_args(), "/ctl"), mac.ssh_argv(mac.parse_args())]
        for argv in commands:
            for option in ("-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oIdentitiesOnly=yes", "-oUserKnownHostsFile=/known"):
                self.assertIn(option, argv)

    def test_option_like_host_and_unsafe_name_are_rejected(self):
        linux, mac = load("mic-share-receive-linux"), load("mic-share-receive-macos")
        cases = [(linux, ["--host=-oProxyCommand=x"]), (mac, ["--host=-oProxyCommand=x"]),
                 (linux, ["--host", "u@h", "--name", "a b"]), (linux, ["--host", "u@h", "--description", "a b"])]
        for module, extra in cases:
            with self.subTest(extra=extra), mock.patch.object(sys, "argv", ["receive", "--identity", "/key"] + extra), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                module.parse_args()

    def test_launchd_template_parses(self):
        path = ROOT / "templates/launchd/io.nous.lanmouse-suite.mic-share.plist"
        value = plistlib.loads(path.read_bytes())
        self.assertIn("--host", value["ProgramArguments"])


if __name__ == "__main__":
    unittest.main()
