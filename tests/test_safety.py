import pytest
from long.safety import Risk, classify

R, M, D, B = Risk.READ, Risk.MUTATE, Risk.DESTRUCTIVE, Risk.BLOCKED

CASES = [
    (["status"], R), (["log", "--oneline", "-5"], R), (["diff", "--staged"], R), (["show", "HEAD"], R),
    (["branch"], R), (["branch", "-a"], R), (["branch", "--show-current"], R), (["branch", "feature"], M),
    (["branch", "-d", "old"], M), (["branch", "-D", "old"], D), (["branch", "-m", "new"], M),
    (["tag"], R), (["tag", "-l", "v*"], R), (["tag", "v1.0"], M), (["tag", "-d", "v1.0"], M),
    (["stash", "list"], R), (["stash"], M), (["stash", "pop"], M), (["stash", "drop"], D), (["stash", "clear"], D),
    (["remote", "-v"], R), (["remote", "add", "o", "u"], M),
    (["config", "--get", "user.name"], R), (["config", "user.name", "x"], M),
    (["add", "."], M), (["commit", "-m", "x"], M), (["commit", "--amend", "-m", "x"], M),
    (["reset", "HEAD~1"], M), (["reset", "--soft", "HEAD~1"], M), (["reset", "--hard"], D),
    (["clean", "-n"], R), (["clean", "-fd"], D),
    (["checkout", "main"], M), (["checkout", "-b", "x"], M), (["checkout", "--", "file"], D), (["checkout", "."], D),
    (["restore", "--staged", "f"], M), (["restore", "f"], D),
    (["switch", "main"], M), (["switch", "-f", "main"], D),
    (["push"], M), (["push", "origin", "main"], M), (["push", "--force"], D), (["push", "-f"], D),
    (["push", "--force-with-lease"], D), (["push", "origin", "+main"], D), (["push", "origin", ":old"], D),
    (["push", "--delete", "origin", "x"], D),
    (["rebase", "main"], M), (["rebase", "-i", "HEAD~3"], D),
    (["merge", "x"], M), (["pull"], M), (["fetch"], M),
    (["reflog"], R), (["reflog", "expire", "--all"], D), (["gc", "--prune=now"], D),
    (["rm", "f"], D), (["rm", "--cached", "f"], M),
    (["diff", "--output=/tmp/x"], M), (["log", "--ext-diff"], M),
    (["frobnicate"], M),
    (["-c", "core.sshCommand=evil", "fetch"], B), (["-ccore.x=y", "status"], B),
    (["status", "--upload-pack=evil"], B), ([], B), (["!rm -rf /"], B), (["../x"], B),
    (["-C", "sub", "status"], R),
]


@pytest.mark.parametrize("argv,expected", CASES, ids=[" ".join(c[0]) or "empty" for c in CASES])
def test_classify(argv, expected):
    got = classify(argv)
    assert got.risk is expected, f"{argv}: got {got.risk.name} ({got.reason})"


from long.safety import classify_gh


def test_gh_allowlist():
    assert classify_gh(["auth", "status"]).risk is Risk.READ
    assert classify_gh(["repo", "view"]).risk is Risk.READ
    v = classify_gh(["repo", "create", "x", "--private", "--source=.", "--remote=origin"])
    assert v.risk is Risk.MUTATE and v.subcommand == "gh repo create"
    assert classify_gh(["repo", "create", "x", "--public", "--source", "."]).risk is Risk.DESTRUCTIVE


@pytest.mark.parametrize("argv", [
    ["repo", "create", "x"],                              # no visibility
    ["repo", "create", "x", "--private", "--public"],     # ambiguous
    ["repo", "create", "x", "--private", "--clone"],      # not allowed flag
    ["repo", "create", "--private"],                      # no name
    ["repo", "delete", "x", "--yes"],
    ["api", "-X", "DELETE", "repos/a/b"],
    ["auth", "token"],
    ["repo", "view", "--web"],
])
def test_gh_blocked(argv):
    assert classify_gh(argv).risk is Risk.BLOCKED


def test_gh_pr_classification():
    assert classify_gh(["pr", "create"]).risk is Risk.MUTATE
    assert classify_gh(["pr", "create"]).subcommand == "gh pr create"
    assert classify_gh(["pr", "create", "--title", "T", "--body", "B", "--base", "main", "--draft"]).risk is Risk.MUTATE
    assert classify_gh(["pr", "create", "--fill", "-B=develop"]).risk is Risk.MUTATE
    for sub in ("view", "list", "status"):
        assert classify_gh(["pr", sub]).risk is Risk.READ
    assert classify_gh(["pr", "view", "12", "--json", "title"]).risk is Risk.READ


@pytest.mark.parametrize("argv", [
    ["pr", "create", "--web"], ["pr", "create", "--body-file", "/etc/passwd"], ["pr", "create", "-F", "x"],
    ["pr", "create", "--repo", "evil/x"], ["pr", "create", "--title"], ["pr", "create", "stray"],
    ["pr", "create", "--template", "t.md"], ["pr", "merge", "1"], ["pr", "close", "1"], ["pr", "comment", "1"],
    ["pr", "checkout", "1"], ["pr"], ["pr", "view", "--web"], ["pr", "list", "-R", "a/b"], ["pr", "status", "--repo=a/b"],
])
def test_gh_pr_blocked(argv):
    assert classify_gh(argv).risk is Risk.BLOCKED


# Program-execution options are BLOCKED in every mode. Git accepts unique
# prefixes of long options, so the exact option name is not enough.
@pytest.mark.parametrize("argv", [
    ["grep", "-Otouch /tmp/x", "needle"],
    ["grep", "-pOtouch /tmp/x", "needle"],
    ["grep", "-O", "touch /tmp/x", "needle"],
    ["grep", "--open-files-in-pager=touch /tmp/x", "needle"],
    ["grep", "--op=touch /tmp/x", "needle"],
    ["grep", "-efoo", "-Otouch /tmp/x", "needle"],
    ["clone", "-u", "touch /tmp/x", "u", "d"],
    ["clone", "-utouch /tmp/x", "u", "d"],
    ["clone", "-qu", "touch /tmp/x", "u", "d"],
    ["clone", "--upload-pack=touch /tmp/x", "u", "d"],
    ["clone", "--up=touch /tmp/x", "u", "d"],
    ["clone", "--u=touch /tmp/x", "u", "d"],
    ["clone", "-c", "core.sshCommand=evil", "u", "d"],
    ["clone", "-cuser.name=t", "u", "d"],
    ["clone", "--config", "core.sshCommand=evil", "u", "d"],
    ["clone", "--co=core.sshCommand=evil", "u", "d"],
    ["clone", "--template", "/tmp/t", "u", "d"],
    ["clone", "--te=/tmp/t", "u", "d"],
    ["fetch", "--upload-pack=evil", "origin"],
    ["fetch", "--upl=evil", "origin"],
    ["pull", "--upload-pack", "evil", "origin"],
    ["ls-remote", "--upload-pack", "evil", "u"],
    ["push", "--exec=evil", "origin"],
    ["push", "--e=evil", "origin"],
    ["push", "--receive-pack=evil", "origin"],
    ["push", "--rece=evil", "origin"],
    ["rebase", "--exec", "touch /tmp/x", "main"],
    ["rebase", "--ex=touch /tmp/x", "main"],
    ["rebase", "-x", "touch /tmp/x", "main"],
    ["rebase", "-qx", "touch /tmp/x", "main"],
    ["archive", "--exec=evil", "--remote", "host", "HEAD"],
    ["archive", "--e=evil", "--remote", "host", "HEAD"],
])
def test_program_execution_options_are_blocked(argv):
    assert classify(argv).risk is Risk.BLOCKED


# git accepts any unambiguous abbreviation of a long option, so a DESTRUCTIVE flag
# spelled short (`reset --har`, `push --force-w`) must not fall back to MUTATE —
# in auto mode MUTATE runs without asking.
@pytest.mark.parametrize("argv", [
    ["reset", "--har"],
    ["reset", "--merg"],
    ["push", "--force-w", "origin", "main"],
    ["push", "--del", "origin", "x"],
    ["push", "--mir", "origin"],
    ["push", "--prun", "origin"],
    ["rebase", "--roo"],
    ["rebase", "--inter", "HEAD~2"],
    ["rebase", "-iq", "HEAD~2"],
    ["checkout", "--forc", "main"],
    ["switch", "--disc", "main"],
    ["switch", "--forc", "main"],
    ["worktree", "remove", "--forc", "x"],
    ["gc", "--prun=now"],
])
def test_abbreviated_destructive_flags_stay_destructive(argv):
    assert classify(argv).risk is Risk.DESTRUCTIVE


@pytest.mark.parametrize("argv,expected", [
    (["gc", "--prun=never"], M),          # abbreviation of the value, not the option
    (["push", "--tags", "origin"], M),    # not an abbreviation of a destructive flag
    (["log", "--oneline", "-5"], R),
    (["diff", "--stat"], R),
])
def test_abbreviations_do_not_over_classify(argv, expected):
    assert classify(argv).risk is expected


@pytest.mark.parametrize("argv", [
    ["clone", "-b", "main", "u", "d"],          # -b consumes the next arg
    ["clone", "-bmain", "u", "d"],              # and the rest of its cluster
    ["fetch", "--up=evil", "origin"],           # ambiguous for fetch: git rejects it
    ["push", "--rec=evil", "origin"],           # ambiguous for push: git rejects it
    ["diff", "-O", "/tmp/order", "HEAD"],       # -O means orderfile here, not pager
    ["log", "-pO/tmp/order"],
    ["diff", "--", "--exec=evil"],              # after -- these are pathspecs
    ["log", "--", "-O"],
    ["grep", "-e", "-O", "needle"],              # -O is the pattern after -e
])
def test_lookalike_options_are_not_blocked(argv):
    assert classify(argv).risk is not Risk.BLOCKED
