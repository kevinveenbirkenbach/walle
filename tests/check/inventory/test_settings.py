import os
import secrets
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SECRET = f"x{secrets.token_hex(12)}"
ENCRYPTED = "!vault |\n          $ANSIBLE_VAULT;1.1;AES256\n          6b657074\n          3031\n"
ROLE = "applications:\n  web-app-hermes:\n    credentials:\n      robot: {value}\n"
FINE = """\
ansible_become_password: "<vault: password of the administrator>"
vault_password_file: /srv/live/.password
api_key: "{{ lookup('env', 'KEY') }}"
public_key: aGVsbG8gd29ybGQ=
quota: {tokens: 500000, reset_password: true}
token: ""
address: https://git.example.org/robot
api: {api_key: null, bot_token: ~, ssh_private_key: ~/.ssh/id_ed25519, seed: 42}
secret: {enabled: true, length: 20, name: "{{ hostvars['walle']['secret'] | default('') }}", reason: chat with the owner}
secrets: {robot: [wifi_password, matrix_access_token], compose: {file: ./password}}
hints: {password_url: git.example.org, tokenType: bearer, max_tokens_output: 4096, secret-name: robot, password_min_length: 12}
jobs: {secrets: inherit, github_token: "${{ secrets.GITHUB_TOKEN }}", update_password: on_create}
db_password: "{{ a if x == 'y' else b | regex_replace('-', '') }}"
other_password: "{{ '<vault: password>' if x else '' }}"
compose: {DB_PASSWORD: "${DB_PASSWORD:?is missing}", API_KEY: "${API_KEY:-}"}
# password: see KeePass
note: "The password: it lies in the KeePass, https://social.example.org:443/@robot"
command: "{{ lookup('url', 'https://example.org', token=key) }}"
"""


class SettingsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.repository = self.root / "settings"
        self.environment = {
            "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}",
            "HOME": str(self.root),
            **{f"GIT_{who}_{what}": "invented@example.org" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")},
        }
        self.run_in(self.root, "git", "init", "--quiet", "--initial-branch=main", str(self.repository))

    def run_in(self, folder, *command):
        done = subprocess.run(command, cwd=folder, env=self.environment, capture_output=True, text=True, check=False, timeout=30)
        return done.returncode, done.stdout + done.stderr

    def git(self, *words):
        return self.run_in(self.repository, "git", *words)

    def make(self, target, repository=None):
        where = self.repository if repository is None else repository
        return self.run_in(ROOT, "make", "-s", target, f"REPO={where}")

    def commit(self, name, content):
        path = self.repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        self.assertEqual(self.git("add", "--force", name)[0], 0)
        return self.git("commit", "--quiet", "--message=x")

    def unguarded(self, *words):
        status, shown = self.git("-c", f"core.hooksPath={os.devnull}", *words)
        self.assertEqual(status, 0, shown)

    def side(self, files):
        """
        Args:
            files: name and content of what each new commit of the branch side holds; None removes it again.
        """
        self.unguarded("switch", "--quiet", "--create", "side")
        for name, content in files:
            if content is None:
                self.unguarded("rm", "--quiet", name)
            else:
                (self.repository / name).write_text(content, encoding="utf-8")
                self.unguarded("add", name)
            self.unguarded("commit", "--quiet", "--message=x")
        self.unguarded("switch", "--quiet", "main")

    def commits(self):
        return int(self.git("rev-list", "--count", "--all")[1])


class GuardTest(SettingsTest):
    def setUp(self):
        super().setUp()
        status, shown = self.make("guard-settings")
        self.assertEqual(status, 0, shown)

    def assert_refused(self, name, content, *words):
        before = self.commits()
        status, shown = self.commit(name, content)
        self.assertNotEqual(status, 0)
        self.assertEqual(self.commits(), before)
        self.assertNotIn(SECRET, shown)
        for word in (name, *words):
            self.assertIn(word, shown)
        self.git("rm", "--quiet", "--cached", "--force", name)

    def test_a_plain_secret_is_refused_without_being_printed(self):
        for number, (content, word) in enumerate(
            (
                (ROLE.format(value=SECRET), "web-app-hermes.credentials.robot"),
                (ROLE.format(value=f"!vault {SECRET}"), "credentials.robot"),
                (ROLE.format(value=ENCRYPTED.replace("3031", SECRET)), "credentials.robot"),
                (ROLE.format(value="4711"), "credentials.robot"),
                (f"ansible_become_password: {SECRET}\n", "ansible_become_password"),
                (f"a: &x\n  token: {SECRET}\nb: *x\n", "a.token"),
                (f"one: 1\n---\nlist: [{{private_key: {SECRET}}}]\n", "list.private_key"),
                (f"# old_password: {SECRET}\n", "line 1"),
                (f"note: https://robot:{SECRET}@git.example.org/x\n", "line 1"),
                (f"note: https://robot:a/{SECRET}@git.example.org/x\n", "line 1"),
                *((f"{name}: {SECRET}\n", name) for name in ("ansible_become_pass", "wifi_psk", "s3_access_key", "botToken", "apiKey")),
                *((f"{name}: {SECRET}\n", name) for name in ("password_wifi", "mail_password_old", "password2", "tokenOfTheBox")),
                ("password_wifi: 4711\n", "password_wifi"),
                (f"passwords: {{wifi: three words {SECRET}}}\n", "passwords.*"),
                (f"environment: [HERMES_API_KEY={SECRET}]\n", "HERMES_API_KEY"),
                (f"environment:\n  - {{name: HERMES_API_KEY, value: {SECRET}}}\n", "HERMES_API_KEY"),
                (f"file: |\n  LIMIT=4\n  HERMES_API_KEY={SECRET}\n", "HERMES_API_KEY"),
                (f"password: {{value: {SECRET}}}\n", "password.*"),
                (f"passwords: {{robot: {SECRET}}}\n", "passwords.*"),
                ("passwords: {robot: 12345678}\n", "passwords.*"),
                ("environment:\n  - {name: DB_PASSWORD, value: 12345678}\n", "DB_PASSWORD.*"),
                (f"api_tokens: {{{SECRET}: {{user: robot}}}}\n", "api_tokens.*.*"),
                (f"environment:\n  - {{key: {SECRET}, value: A_TOKEN={SECRET}}}\n", "environment.value, line 1: A_TOKEN"),
                (f"PGPASSWORD: {SECRET}\n", "PGPASSWORD"),
                (f"# old password: {SECRET} (since May)\n", "line 1"),
                (f"note: redis://:{SECRET}@redis.example.org/0\n", "line 1"),
                (f"command: tunnel run --token {SECRET}1\n", "command"),
                (f"password: \"{{{{ lookup('hashi_vault', 'secret=x token={SECRET}') }}}}\"\n", "password"),
                (f"tokens: [{SECRET}]\n", "tokens"),
                (f"x: 1  # password: {SECRET}\n", "line 1"),
                (ROLE.format(value=f"${SECRET}"), "credentials.robot"),
                (f"password: \"{{{{ '{SECRET}' }}}}\"\n", "password"),
                (f"password: \"{{{{ x | default('{SECRET}') }}}}\"\n", "password"),
                (f"password: \"{{{{ a }}}}{SECRET}{{{{ b }}}}\"\n", "password"),
                ("password: 4711\n", "password"),
            )
        ):
            with self.subTest(content=content):
                self.assert_refused(f"host_vars/{number}.yml", content, word)

    def test_a_key_is_known_by_its_look_in_every_file(self):
        begin = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
        for number, key in enumerate(("ghp_" + "a" * 36, "sk-" + "ant-" + "b" * 30, "syt_" + "c" * 20, "1" * 9 + ":" + "d" * 35, begin)):
            with self.subTest(key=key):
                self.assert_refused(f"notes-{number}.md", f"one\nsee {key}\n", "line 2")

    def test_other_files_with_a_plain_secret_are_refused(self):
        self.assert_refused("robot.env", f"export HERMES_API_KEY={SECRET}\n", "HERMES_API_KEY")
        self.assert_refused("robot.toml", f'token = "{SECRET}"\n', "token")
        self.assert_refused("more.toml", f'password = """{SECRET}"""\n', "password")
        for number, line in enumerate((f"PGPASSWORD={SECRET}", f"PASSWORD_WIFI={SECRET}", f"AUTHTOKEN={SECRET}", f"PASSWORD=;{SECRET}", f'PASSWORD="{SECRET}')):
            self.assert_refused(f"more{number}.env", f"{line}\n", "line 1")
        self.assert_refused("notes.md", f"**Password:** {SECRET}\n", "line 1")
        self.assert_refused("half.yml.j2", f"{{% for x in y %}}\npassword: {SECRET}\n a: [\n", "line 2")
        self.assert_refused("robot.json", f'{{"password": "{SECRET}"}}', "password")
        self.assert_refused("tabs.json", f'{{\n\t"password":\t"{SECRET}"\n}}', "password")
        self.assert_refused("robot.conf", f"password: two words {SECRET}\n", "password")
        self.assert_refused("inventory.ini", f"walle ansible_host=192.0.2.1 ansible_become_password={SECRET}\n", "line 1")
        self.assert_refused("host.yml.j2", "{% if x %}\n" + ROLE.format(value=SECRET) + "{% endif %}\n", "credentials.robot")
        self.assert_refused("host.yml.bak", ROLE.format(value=SECRET), "credentials.robot")
        self.assert_refused("README.md", f"The password: {SECRET}\n", "line 1")

    def test_what_nobody_can_read_is_refused(self):
        self.assert_refused("broken.yml", f"password: '{SECRET}\n")
        self.assert_refused("picture.bin", b"\xff\xfe\x00")
        self.assert_refused("live/.password", SECRET)
        self.assert_refused(".vault_pass", SECRET)
        self.assert_refused("robot.kdbx", "x")

    def test_encrypted_values_and_harmless_ones_pass(self):
        whole = "$ANSIBLE_VAULT;1.1;AES256\n6b657074\n"
        for name, content in (
            ("vaulted.yml", ROLE.format(value=ENCRYPTED)),
            ("fine.yml", FINE),
            ("whole.yml", whole),
            ("robot.env", "API_KEY=${API_KEY}  # note\nPASSWORD=\nLIMIT=4\nTOKEN=$OTHER\n"),
            ("robot.sh", 'token="$(cat /run/secrets/token)"\nif [ "$token" == "x" ]; then echo; fi\n'),
            ("README.md", "The token lies in the vault.\nPassword: it lies in the KeePass\nWrite `API_KEY=<key>`\n"),
            ("tabs.json", '{\n\t"password":\t""\n}'),
            ("host.yml.j2", "{{ ansible_managed | comment }}\n{% if x %}\npassword: {{ lookup('env', 'KEY') }}\n{% endif %}\n"),
            ("walle.png", b"\x89PNG\r\n\x1a\n\xff"),
        ):
            with self.subTest(name=name):
                status, shown = self.commit(name, content)
                self.assertEqual(status, 0, shown)

    def test_a_long_line_is_read_in_no_time(self):
        for number, line in enumerate(("0123456789abcdef" * 6000, f"limit: a{' ' * 4000}b", " " * 20000 + "x")):
            with self.subTest(number=number):
                self.assertEqual(self.commit(f"long{number}.conf", f"{line}\n")[0], 0)
        self.assert_refused("long.conf", f"password: {'a' * 40000}\n", "line 1")

    def test_a_key_in_the_message_of_a_commit_is_refused(self):
        self.commit("a.yml", "a: 1\n")
        key = "ghp_" + "a" * 36
        status, shown = self.git("commit", "--quiet", "--allow-empty", f"--message=see {key}")
        self.assertNotEqual(status, 0)
        self.assertIn("message", shown)
        self.assertNotIn(key, shown)
        self.assertEqual(self.commits(), 1)

    def test_somebody_may_go_to_an_old_commit_that_a_tag_names(self):
        self.commit("a.yml", "a: 1\n")
        self.side([("b.yml", f"password: {SECRET}\n")])
        self.unguarded("tag", "old", "side")
        self.unguarded("branch", "--quiet", "--delete", "--force", "side")
        self.assertEqual(self.git("switch", "--quiet", "--detach", "old")[0], 0)
        self.assertNotEqual(self.git("switch", "--quiet", "--create", "new")[0], 0)

    def test_a_file_that_points_back_to_itself_ends(self):
        self.assertEqual(self.commit("loop.yml", "a: &x\n  b: *x\n")[0], 0)

    def test_the_commit_counts_and_not_the_folder(self):
        path = self.repository / "x.yml"
        path.write_text(f"password: {SECRET}\n", encoding="utf-8")
        self.git("add", "x.yml")
        path.write_text('password: ""\n', encoding="utf-8")
        self.assertNotEqual(self.git("commit", "--quiet", "--message=x")[0], 0)
        self.git("add", "x.yml")
        path.write_text(f"password: {SECRET}\n", encoding="utf-8")
        self.assertEqual(self.git("commit", "--quiet", "--message=x")[0], 0)

    def test_no_way_to_make_a_commit_brings_a_plain_secret(self):
        self.commit("a.yml", "a: 1\n")
        self.side([("b.yml", f"password: {SECRET}\n"), ("b.yml", None)])
        self.unguarded("format-patch", "--quiet", f"--output-directory={self.root}", "main..side~1")
        self.run_in(self.root, "git", "clone", "--quiet", str(self.repository), "elsewhere")
        self.unguarded("branch", "--quiet", "--delete", "--force", "side")
        self.git("fetch", "--quiet", str(self.root / "elsewhere"), "refs/remotes/origin/side:refs/remotes/away/side")
        self.commit("c.yml", "c: 1\n")
        before = self.git("rev-parse", "main")
        [patch] = self.root.glob("*.patch")
        for words in (
            ("cherry-pick", "away/side~1"),
            ("rebase", "--quiet", "main", "away/side"),
            ("am", "--quiet", str(patch)),
            ("revert", "--no-edit", "away/side"),
            ("merge", "--quiet", "--no-edit", "away/side"),
            ("reset", "--quiet", "--hard", "away/side"),
            ("branch", "--quiet", "new", "away/side"),
            ("commit", "--quiet", "--no-verify", "--message=x"),
        ):
            with self.subTest(words=words):
                if words[0] == "commit":
                    (self.repository / "d.yml").write_text(f"password: {SECRET}\n", encoding="utf-8")
                    self.git("add", "d.yml")
                status, shown = self.git(*words)
                self.assertNotEqual(status, 0)
                self.assertIn("password is not encrypted", shown)
                self.assertNotIn(SECRET, shown)
                self.assertEqual(self.git("rev-parse", "main"), before)
                self.assertEqual(self.git("branch", "--list", "--format=%(refname)", "new")[1], "")
                for doing in ("cherry-pick", "rebase", "am", "revert", "merge"):
                    self.git("-c", f"core.hooksPath={os.devnull}", doing, "--abort")
                self.unguarded("switch", "--quiet", "--force", "main")

    def test_a_fast_forward_to_a_clean_branch_and_a_rebase_work(self):
        self.commit("a.yml", "a: 1\n")
        self.side([("b.yml", "b: 1\n")])
        self.assertEqual(self.git("merge", "--quiet", "--ff-only", "side")[0], 0)
        self.git("switch", "--quiet", "--create", "more", "HEAD~1")
        self.commit("c.yml", "c: 1\n")
        status, shown = self.git("rebase", "--quiet", "main")
        self.assertEqual((status, self.commits()), (0, 3), shown)

    def test_without_a_python_nothing_is_committed(self):
        self.git("config", "walle.python", str(self.root / "gone"))
        self.assertNotEqual(self.commit("a.yml", "a: 1\n")[0], 0)
        self.git("config", "--unset", "walle.python")
        self.assertNotEqual(self.commit("a.yml", "a: 1\n")[0], 0)


class HistoryTest(SettingsTest):
    def test_a_secret_that_was_deleted_later_is_still_found(self):
        self.commit("x.yml", f"password: {SECRET}\n")
        self.commit("x.yml", 'password: ""\n')
        for target in ("check-settings", "guard-settings"):
            status, shown = self.make(target)
            self.assertNotEqual(status, 0)
            self.assertIn("x.yml", shown)
            self.assertNotIn(SECRET, shown)

    def test_a_clean_history_passes(self):
        self.commit("x.yml", ROLE.format(value=ENCRYPTED))
        self.assertEqual(self.make("check-settings")[0], 0)

    def test_a_secret_that_only_a_merge_brings_is_found(self):
        self.commit("a.yml", "a: 1\n")
        self.side([("b.yml", "b: 1\n")])
        self.commit("c.yml", "c: 1\n")
        self.git("merge", "--quiet", "--no-commit", "side")
        self.commit("a.yml", f"password: {SECRET}\n")
        self.commit("a.yml", "a: 1\n")
        self.git("config", "log.diffMerges", "off")
        self.assertIn("a.yml", self.make("check-settings")[1])

    def test_the_whole_repository_is_looked_at_from_every_folder_of_it(self):
        self.commit("x.yml", f"password: {SECRET}\n")
        self.commit("below/a.yml", "a: 1\n")
        self.git("config", "diff.relative", "true")
        self.assertIn("x.yml", self.make("check-settings", self.repository / "below")[1])

    def test_what_nobody_could_look_at_is_neither_clean_nor_called_a_secret(self):
        self.commit("a.yml", "a: 1\n")
        blob = self.git("rev-parse", "HEAD:a.yml")[1].strip()
        (self.repository / ".git/objects" / blob[:2] / blob[2:]).unlink()
        for target in ("check-settings", "guard-settings"):
            status, shown = self.make(target)
            self.assertNotEqual(status, 0)
            self.assertIn("nobody could look", shown)
            self.assertNotIn("change every secret", shown)
        self.assertFalse((self.repository / ".git/hooks/plain_secrets.py").exists())

    def test_a_clone_without_its_whole_history_is_refused(self):
        self.commit("x.yml", f"password: {SECRET}\n")
        self.commit("x.yml", 'password: ""\n')
        self.run_in(self.root, "git", "clone", "--quiet", "--depth=1", self.repository.as_uri(), "short")
        status, shown = self.make("check-settings", self.root / "short")
        self.assertNotEqual(status, 0)
        self.assertIn("unshallow", shown)

    def test_a_draft_that_was_put_aside_is_no_commit(self):
        self.commit("a.yml", "a: 1\n")
        (self.repository / "a.yml").write_text(f"password: {SECRET}\n", encoding="utf-8")
        self.git("stash")
        self.assertEqual(self.make("check-settings")[0], 0)

    def test_hooks_that_serve_other_repositories_are_left_alone(self):
        self.git("config", "--global", "core.hooksPath", str(self.root / "shared"))
        self.assertNotEqual(self.make("guard-settings")[0], 0)
        self.assertFalse((self.root / "shared").exists())

    def test_another_repository_that_a_hook_names_is_not_looked_at_instead(self):
        self.commit("x.yml", f"password: {SECRET}\n")
        self.run_in(self.root, "git", "init", "--quiet", "other")
        self.environment["GIT_DIR"] = str(self.repository / ".git")
        status, shown = self.make("guard-settings", self.root / "other")
        self.assertEqual(status, 0, shown)
        self.assertTrue((self.root / "other/.git/hooks/pre-commit").exists())

    def test_a_hook_of_somebody_else_is_kept(self):
        hook = self.repository / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("mine", encoding="utf-8")
        self.assertNotEqual(self.make("guard-settings")[0], 0)
        self.assertEqual(hook.read_text(encoding="utf-8"), "mine")

    def test_guarding_twice_is_fine_and_a_wrong_folder_is_refused(self):
        self.assertEqual([self.make("guard-settings")[0] for _ in range(2)], [0, 0])
        for folder in ("", self.root, self.root / "gone", ROOT):
            with self.subTest(folder=folder):
                self.assertNotEqual(self.make("guard-settings", folder)[0], 0)


if __name__ == "__main__":
    unittest.main()
