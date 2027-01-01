"""Select local unittest modules. Full discovery remains the merge gate."""
import argparse
import ast
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys

CRITICAL = {"tests.test_approval_manager", "tests.test_local_auth_api", "tests.test_tool_contract_runtime"}
# Include the shipped example without executing arbitrary tools generated in a local workspace.
TEST_ROOTS = ("tests", "generated_tools/note_evidence_check/tests")


def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf8", stderr=subprocess.PIPE)


def changes(base):
    # Keep both sides of moves. The old module may have consumers missing from today's graph.
    diff = ("diff", "--no-renames", "--name-only", "-z")
    names = git(*diff, "--cached") + git(*diff) + git("ls-files", "--others", "--exclude-standard", "-z")
    if base:
        commit = git("rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").strip()
        names += git(*diff, f"{commit}...HEAD")
    return set(names.split("\0")) - {""}


def imports(path):
    for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            parts = list(path.parts[:-node.level]) if node.level else []
            if node.module:
                parts.append(node.module)
            yield ".".join(parts)
            # 'from package import child' can import a submodule, not just a symbol.
            for alias in node.names:
                yield ".".join([*parts, alias.name])


def affected(paths, *, nearest=False):
    if not paths:
        return set()
    changed = {Path(p) for p in paths}
    if any(not p.is_file() or p.suffix != ".py" or p.name == "__init__.py"
           or p.parts[0] not in {"app", "tests"} or p.parts[:2] in {
               ("app", "core"), ("app", "domain"), ("app", "db")
           } for p in changed):
        return None
    files = {Path(p) for p in git("ls-files", "-co", "--exclude-standard", "-z", "--", "*.py").split("\0")
             if p.startswith(("app/", "tests/"))}
    tests = {p for p in files if p.parts[0] == "tests" and p.name.startswith("test")}
    if nearest and changed <= tests:
        return {module(p) for p in changed}
    consumers = defaultdict(set)
    for path in files:
        for name in imports(path):
            consumers[name].add(path)

    selected = set()
    for path in changed:
        # Shared application bootstrap can reach almost every integration test.
        # During edits, stop at the closest tested layer for each changed file.
        layer, seen = {path}, set()
        while layer:
            seen.update(layer)
            if nearest and layer & tests:
                break
            layer = {user for file in layer for user in consumers[module(file)]} - seen
        hits = seen & tests
        # Check each input separately. A mapped change must never mask an unknown one.
        if not hits:
            return None
        selected.update(module(p) for p in hits)
    return selected


def module(path):
    parts = path.with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def plan(tier, base):
    if tier == "nightly":
        return {"mode": "nightly", "commands": [["scripts/run_evals.py", "--no-write"]]}
    reason = "full regression"
    if tier != "full":
        try:
            paths = changes(base)
            selected = affected(paths, nearest=tier == "dev")
            if selected is not None:
                if tier == "commit":
                    selected.update(CRITICAL)
                tests = sorted(selected)
                return {"mode": "selected" if tests else "none", "changes": sorted(paths), "tests": tests,
                        "commands": [["-m", "unittest", *tests]] if tests else []}
            reason = "shared, removed or unmapped input"
        except (OSError, subprocess.CalledProcessError, SyntaxError, UnicodeError) as error:
            reason = f"cannot resolve impact ({type(error).__name__})"
    commands = []
    for root in TEST_ROOTS:
        command = ["-m", "unittest", "discover", "-s", root]
        # Package tests need dotted imports. Standalone tool tests lack an __init__.py.
        if (Path(root) / "__init__.py").is_file():
            command.extend(["-t", "."])
        commands.append(command)
    return {"mode": "full", "reason": reason, "commands": commands}


def audit():
    """Report candidates only. Setup and parameter differences need human review."""
    groups = defaultdict(list)
    for path in sorted(p for root in TEST_ROOTS for p in Path(root).rglob("test*.py")):
        for case in ast.parse(path.read_bytes()).body:
            if not isinstance(case, ast.ClassDef):
                continue
            for method in case.body:
                if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) or not method.name.startswith("test"):
                    continue
                body = ast.Module(body=method.body, type_ignores=[])
                exact = ast.dump(body)
                for node in ast.walk(body):
                    if isinstance(node, ast.Constant):
                        node.value = type(node.value).__name__
                groups[ast.dump(body)].append((f"{path}:{method.lineno} {case.name}.{method.name}", exact))
    for group in groups.values():
        if len(group) > 1:
            kind = "same body" if len({code for _, code in group}) == 1 else "similar structure"
            print(kind, *(location for location, _ in group), sep="\n  ")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tier", choices=["dev", "commit", "full", "nightly", "audit"])
    parser.add_argument("--base", help="Include commits since the merge base with this ref")
    parser.add_argument("--list", action="store_true", help="Print the plan without executing tests")
    parser.add_argument("--model", help="Benchmark an installed local Ollama model during nightly")
    args = parser.parse_args()
    if args.model and (args.tier != "nightly" or args.model.lower().endswith((":cloud", "-cloud"))):
        parser.error("--model requires nightly and a local model")
    if args.tier == "audit":
        audit()
    else:
        result = plan(args.tier, args.base)
        if args.model:
            result["commands"].append(["-m", "evals.ollama_code_mode", "--model", args.model])
        print(json.dumps(result), flush=True)
        if not args.list:
            for command in result["commands"]:
                status = subprocess.call([sys.executable, *command])
                if status:
                    sys.exit(status)
