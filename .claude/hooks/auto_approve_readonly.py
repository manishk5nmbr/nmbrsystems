#!/usr/bin/env python3
"""PreToolUse hook: auto-approve Bash commands made only of read-only pieces.

Handles the compound shapes that defeat static allow rules: `cd X && grep ...`,
`;`/newline chains, pipes, `$(...)`, `for ... do ... done`, `VAR=$(...)`,
`2>/dev/null`. Anything it cannot prove read-only falls through to the normal
permission prompt (no output, exit 0). Approved commands emit a `***` notice.
"""
import json
import re
import shlex
import sys

SIMPLE = {
    "grep", "egrep", "fgrep", "head", "tail", "cat", "ls", "wc", "cut",
    "uniq", "tr", "echo", "printf", "cd", "pwd", "file", "stat", "diff", "jq",
    "basename", "dirname", "realpath", "readlink", "which", "type",
    "true", "false", "test", "[", "column", "nl", "tac", "rev", "comm", "cmp",
    "md5sum", "sha256sum", "whoami", "id", "uname", "printenv",
    "du", "df", "ps", "pgrep", "fold", "expr", "seq", "sleep",
}
GIT_READ = {
    "status", "log", "diff", "show", "blame", "rev-parse", "rev-list",
    "ls-files", "ls-tree", "grep", "merge-base", "diff-tree", "cat-file",
    "describe", "shortlog", "reflog", "for-each-ref", "name-rev", "whatchanged",
}
FLOW = {"do", "done", "then", "else", "fi", "{", "}", "!"}
SAFE_REDIRECT = re.compile(r"^\d?>>?(&\d|/dev/null)$|^&>/dev/null$")
ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def split_segments(cmd):
    """Quote-aware split on shell operators; returns None if unsafe syntax."""
    segs, cur, i, q = [], [], 0, None
    n = len(cmd)
    while i < n:
        c = cmd[i]
        if q == "'":
            cur.append(c)
            if c == "'":
                q = None
        elif q == '"':
            if c == "\\" and i + 1 < n:
                cur.append(cmd[i : i + 2])
                i += 2
                continue
            if c == "`" or (cmd.startswith("$(", i) and not cmd.startswith("$((", i)):
                return None  # command substitution inside quotes: bail
            cur.append(c)
            if c == '"':
                q = None
        else:
            if c == "\\" and i + 1 < n:
                cur.append(cmd[i : i + 2])
                i += 2
                continue
            if c in "'\"":
                q = c
                cur.append(c)
            elif cmd.startswith("$((", i):
                depth, j = 0, i + 1
                while j < n:
                    if cmd[j] == "(":
                        depth += 1
                    elif cmd[j] == ")":
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                cur.append(cmd[i : j + 1])
                i = j + 1
                continue
            elif cmd.startswith("<<", i):
                return None  # heredocs: bail
            elif c == ">":
                # Unquoted redirect: only /dev/null or fd dup (2>&1) allowed.
                j = i + 1
                if j < n and cmd[j] == ">":
                    j += 1
                while j < n and cmd[j] == " ":
                    j += 1
                if not (cmd.startswith("/dev/null", j) or re.match(r"&\d", cmd[j : j + 2])):
                    return None
                end = j + (9 if cmd.startswith("/dev/null", j) else 2)
                cur.append(cmd[i:end])
                i = end
                continue
            elif c in ";|&\n()`" or cmd.startswith("$(", i):
                if c == "&" and cur and cur[-1] in "><":
                    cur.append(c)  # 2>&1
                elif c == "&" and i + 1 < n and cmd[i + 1] == ">":
                    cur.append(c)  # &>/dev/null
                else:
                    segs.append("".join(cur))
                    cur = []
                    if cmd.startswith("$(", i):
                        i += 1
            else:
                cur.append(c)
        i += 1
    if q:
        return None
    segs.append("".join(cur))
    return [s.strip() for s in segs if s.strip()]


def segment_ok(seg):
    try:
        toks = shlex.split(seg, posix=True)
    except ValueError:
        return False
    # Redirect targets were validated in split_segments; drop them here.
    toks = [t for t in toks if not SAFE_REDIRECT.match(t) and t not in ("/dev/null", "&1", "&2")]
    toks = [re.sub(r"\d?>>?(&\d|/dev/null)$", "", t) or t for t in toks]
    toks = [t for t in toks if t not in (">", ">>", "2>", "1>")]
    while toks and (toks[0] in FLOW or ASSIGN.match(toks[0])):
        toks = toks[1:]
    if not toks:
        return True
    head, args = toks[0], toks[1:]
    if head == "for":
        return len(toks) >= 3 and toks[2] == "in"  # list part already split out
    if head in ("if", "while", "until"):
        return segment_ok(" ".join(shlex.quote(a) for a in args)) if args else True
    if head == "sort":
        return not any(a.startswith(("-o", "--output", "--compress")) for a in args)
    if head == "rg":
        return not any(a.startswith("--pre") for a in args)
    if head == "tree":
        return not any(a.startswith("-o") for a in args)
    if head in SIMPLE:
        return True
    if head == "find":
        bad = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0",
               "-fprintf", "-fls"}
        return not any(a in bad for a in args)
    if head == "sed":
        if any(a == "-i" or a.startswith(("-i", "--in-place")) for a in args):
            return False
        scripts = [a for a in args if not a.startswith("-")][:1]
        if "-n" not in args or not scripts:
            return False
        s = re.sub(r"\$\(\([^)]*\)\)", "0", scripts[0])
        return bool(re.fullmatch(r"[\d,;p$ ]+", s))
    if head == "awk":
        prog = " ".join(args)
        return not re.search(r"system|getline|\|\s*\"|print[^;}]*>|printf[^;}]*>", prog)
    if head == "git":
        while args and args[0] in ("-C", "--no-pager"):
            args = args[2:] if args[0] == "-C" else args[1:]
        if not args:
            return False
        sub, rest = args[0], args[1:]
        if any(a.startswith(("--output", "--ext-diff", "--open-files-in-pager", "-O"))
               for a in rest):
            return False
        if sub in GIT_READ:
            return True
        if sub == "branch":
            return not any(a in ("-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move",
                                 "--copy", "-f", "--force", "-u", "--set-upstream-to")
                           for a in rest) and all(a.startswith("-") for a in rest)
        if sub == "stash":
            return rest[:1] in (["list"], ["show"])
        if sub == "remote":
            return rest in ([], ["-v"]) or rest[:1] == ["show"]
        if sub == "config":
            return rest[:1] in (["--get"], ["--list"], ["-l"], ["--get-all"])
        return False
    if head == "systemctl":
        return args[:1] in (["cat"], ["status"], ["show"], ["is-active"], ["is-enabled"],
                            ["list-units"])
    if head in ("python", "python3") and args[:2] == ["-m", "py_compile"]:
        return True
    return False


def main():
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") != "Bash":
            return
        cmd = data.get("tool_input", {}).get("command", "")
        segs = split_segments(cmd)
        if not segs or not all(segment_ok(s) for s in segs):
            return
        short = cmd.strip().replace("\n", " ⏎ ")
        short = short if len(short) <= 120 else short[:117] + "..."
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                "permissionDecisionReason": "read-only command (auto_approve_readonly hook)",
            },
            "systemMessage": f"*** auto-approved read-only: {short}",
        }))
    except Exception:
        return  # fail closed: normal permission prompt


if __name__ == "__main__":
    main()
