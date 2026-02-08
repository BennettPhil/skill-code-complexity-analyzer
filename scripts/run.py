#!/usr/bin/env python3
import argparse
import ast
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from typing import Iterable, List

SUPPORTED_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx"}
SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv"}


@dataclass
class FunctionMetric:
    language: str
    file: str
    function: str
    line_start: int
    line_end: int
    length: int
    cyclomatic: int
    cognitive: int
    score: float


def score_function(cyclomatic: int, cognitive: int, length: int) -> float:
    return round((cyclomatic * 1.5) + (cognitive * 1.2) + (length * 0.1), 2)


def iter_source_files(paths: Iterable[str]) -> Iterable[str]:
    seen = set()
    for raw_path in paths:
        path = os.path.abspath(raw_path)
        if os.path.isfile(path):
            ext = os.path.splitext(path)[1].lower()
            if ext in SUPPORTED_EXTENSIONS and path not in seen:
                seen.add(path)
                yield path
            continue
        if not os.path.isdir(path):
            continue
        for root, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in files:
                ext = os.path.splitext(name)[1].lower()
                if ext not in SUPPORTED_EXTENSIONS:
                    continue
                full = os.path.join(root, name)
                if full in seen:
                    continue
                seen.add(full)
                yield full


def walk_metric_nodes(root: ast.AST) -> Iterable[ast.AST]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            stack.append(child)


def python_cyclomatic(func_node: ast.AST) -> int:
    count = 1
    for node in walk_metric_nodes(func_node):
        if isinstance(
            node,
            (
                ast.If,
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.ExceptHandler,
                ast.With,
                ast.AsyncWith,
                ast.IfExp,
            ),
        ):
            count += 1
        elif isinstance(node, ast.BoolOp):
            count += max(0, len(node.values) - 1)
        elif isinstance(node, ast.comprehension):
            count += 1 + len(node.ifs)
        elif isinstance(node, ast.Match):
            count += max(0, len(node.cases) - 1)
    return count


def python_cognitive(func_node: ast.AST) -> int:
    def visit(node: ast.AST, nesting: int) -> int:
        total = 0
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue

            is_branch = isinstance(
                child,
                (
                    ast.If,
                    ast.For,
                    ast.AsyncFor,
                    ast.While,
                    ast.ExceptHandler,
                    ast.Try,
                    ast.Match,
                    ast.With,
                    ast.AsyncWith,
                ),
            )
            if is_branch:
                total += 1 + nesting
                total += visit(child, nesting + 1)
            else:
                if isinstance(child, ast.BoolOp):
                    total += max(0, len(child.values) - 1)
                total += visit(child, nesting)
        return total

    return visit(func_node, 0)


def python_full_name(node: ast.AST, parents: dict) -> str:
    parts = [node.name]
    cursor = node
    while cursor in parents:
        cursor = parents[cursor]
        if isinstance(cursor, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            parts.append(cursor.name)
    return ".".join(reversed(parts))


def analyze_python(path: str, rel_path: str) -> List[FunctionMetric]:
    results: List[FunctionMetric] = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source, filename=path)
    except Exception as exc:
        print(f"warning: skipped {rel_path}: {exc}", file=sys.stderr)
        return results

    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        line_start = getattr(node, "lineno", 1)
        line_end = getattr(node, "end_lineno", line_start)
        length = max(1, line_end - line_start + 1)
        cyclomatic = python_cyclomatic(node)
        cognitive = python_cognitive(node)
        score = score_function(cyclomatic, cognitive, length)
        results.append(
            FunctionMetric(
                language="python",
                file=rel_path,
                function=python_full_name(node, parents),
                line_start=line_start,
                line_end=line_end,
                length=length,
                cyclomatic=cyclomatic,
                cognitive=cognitive,
                score=score,
            )
        )
    return results


JS_FUNCTION_PATTERNS = [
    re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{"),
    re.compile(
        r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>\s*\{"
    ),
    re.compile(
        r"^\s*(?:public\s+|private\s+|protected\s+)?(?:static\s+)?(?:async\s+)?([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{"
    ),
]

JS_RESERVED_METHODS = {"if", "for", "while", "switch", "catch", "function"}


def find_js_function(lines: List[str], start: int):
    line = lines[start]
    name = None
    for pattern in JS_FUNCTION_PATTERNS:
        match = pattern.match(line)
        if match:
            name = match.group(1)
            break
    if not name or name in JS_RESERVED_METHODS:
        return None
    open_brace_index = line.find("{")
    if open_brace_index < 0:
        return None

    balance = line[open_brace_index:].count("{") - line[open_brace_index:].count("}")
    end = start
    while balance > 0 and end + 1 < len(lines):
        end += 1
        balance += lines[end].count("{")
        balance -= lines[end].count("}")
    return name, start, end


def js_cyclomatic(body: str) -> int:
    patterns = [
        r"\bif\b",
        r"\bfor\b",
        r"\bwhile\b",
        r"\bcase\b",
        r"\bcatch\b",
        r"\?",
        r"&&",
        r"\|\|",
    ]
    return 1 + sum(len(re.findall(p, body)) for p in patterns)


def js_cognitive(lines: List[str]) -> int:
    cognitive = 0
    nesting = 0
    for line in lines:
        stripped = line.strip()
        if re.search(r"\b(if|for|while|switch|catch|case)\b", stripped):
            control_count = len(re.findall(r"\b(if|for|while|switch|catch|case)\b", stripped))
            cognitive += control_count * (1 + max(0, nesting))
        elif "&&" in stripped or "||" in stripped:
            cognitive += stripped.count("&&") + stripped.count("||")

        open_count = line.count("{")
        close_count = line.count("}")
        nesting += open_count - close_count
        if nesting < 0:
            nesting = 0
    return cognitive


def analyze_js_ts(path: str, rel_path: str) -> List[FunctionMetric]:
    results: List[FunctionMetric] = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except Exception as exc:
        print(f"warning: skipped {rel_path}: {exc}", file=sys.stderr)
        return results

    i = 0
    while i < len(lines):
        found = find_js_function(lines, i)
        if not found:
            i += 1
            continue
        name, start, end = found
        body_lines = lines[start : end + 1]
        body = "\n".join(body_lines)
        cyclomatic = js_cyclomatic(body)
        cognitive = js_cognitive(body_lines)
        length = max(1, end - start + 1)
        language = "typescript" if path.endswith((".ts", ".tsx")) else "javascript"
        score = score_function(cyclomatic, cognitive, length)
        results.append(
            FunctionMetric(
                language=language,
                file=rel_path,
                function=name,
                line_start=start + 1,
                line_end=end + 1,
                length=length,
                cyclomatic=cyclomatic,
                cognitive=cognitive,
                score=score,
            )
        )
        i = end + 1
    return results


def analyze_file(path: str, base_dir: str) -> List[FunctionMetric]:
    rel_path = os.path.relpath(path, base_dir)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        return analyze_python(path, rel_path)
    return analyze_js_ts(path, rel_path)


def print_table(rows: List[FunctionMetric], top: int) -> None:
    show = rows[:top]
    if not show:
        print("No functions found in supported source files.")
        return
    header = (
        f"{'rank':<4} {'lang':<10} {'file':<35} {'function':<30} "
        f"{'cyclo':>5} {'cog':>5} {'len':>5} {'score':>6}"
    )
    print(header)
    print("-" * len(header))
    for idx, row in enumerate(show, start=1):
        print(
            f"{idx:<4} {row.language:<10} {row.file[:35]:<35} {row.function[:30]:<30} "
            f"{row.cyclomatic:>5} {row.cognitive:>5} {row.length:>5} {row.score:>6.2f}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compute function complexity metrics (cyclomatic, cognitive, length) and rank results."
    )
    parser.add_argument("paths", nargs="*", default=["."], help="Files or directories to analyze.")
    parser.add_argument("--top", type=int, default=20, help="Number of top complex functions to display.")
    parser.add_argument(
        "--fail-threshold",
        type=float,
        default=None,
        help="Fail with exit code 1 if any function score is >= threshold.",
    )
    parser.add_argument("--json", action="store_true", help="Output JSON instead of table text.")
    args = parser.parse_args()

    base_dir = os.getcwd()
    metrics: List[FunctionMetric] = []
    for path in iter_source_files(args.paths):
        metrics.extend(analyze_file(path, base_dir))

    metrics.sort(key=lambda item: item.score, reverse=True)
    threshold_failed = False
    failing_functions = []
    if args.fail_threshold is not None:
        failing_functions = [m for m in metrics if m.score >= args.fail_threshold]
        threshold_failed = len(failing_functions) > 0

    if args.json:
        payload = {
            "summary": {
                "files_scanned": len(list(iter_source_files(args.paths))),
                "functions_found": len(metrics),
                "top": args.top,
                "threshold": args.fail_threshold,
                "status": "fail" if threshold_failed else "pass",
            },
            "results": [asdict(m) for m in metrics[: args.top]],
            "threshold_failures": [asdict(m) for m in failing_functions[: args.top]],
        }
        print(json.dumps(payload, indent=2))
    else:
        print_table(metrics, args.top)
        status = "FAIL" if threshold_failed else "PASS"
        print(f"\nStatus: {status}")
        if args.fail_threshold is not None:
            print(f"Threshold: score >= {args.fail_threshold}")
            print(f"Violations: {len(failing_functions)}")

    return 1 if threshold_failed else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        raise SystemExit(2)