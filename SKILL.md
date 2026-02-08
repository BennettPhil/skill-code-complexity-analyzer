---
name: code-complexity-analyzer
description: Analyze Python, JavaScript, and TypeScript functions and rank the most complex ones for refactoring and CI gates.
version: 0.1.0
license: Apache-2.0
---

# Code Complexity Analyzer

## Purpose

Use this skill to scan source files and rank the most complex functions by cyclomatic complexity, cognitive complexity, and function length. Use it to identify refactor targets and enforce a CI threshold.

## Instructions

1. Run `python scripts/run.py --help` to confirm available flags.
2. Run `python scripts/run.py <path ...>` with one or more files or directories.
3. Use `--top <N>` to control how many functions are displayed.
4. Use `--fail-threshold <score>` to fail CI when any function score exceeds the threshold.
5. Use `--json` when you need machine-readable output for downstream automation.
6. Review the ranked functions and prioritize refactors starting from the highest score.

## Inputs

- Positional paths: files or directories to scan (defaults to `.`).
- Optional flags:
  - `--top <int>`: number of rows to show.
  - `--fail-threshold <float>`: fail if any function score is greater than or equal to this value.
  - `--json`: emit JSON instead of table output.

## Outputs

- Ranked list of functions with:
  - `cyclomatic`
  - `cognitive`
  - `length`
  - `score`
- Process exit codes:
  - `0`: success and threshold passed.
  - `1`: threshold failed.
  - `2`: runtime or argument error.

## Constraints

- Python metrics are AST-based and more accurate than JavaScript/TypeScript metrics.
- JavaScript/TypeScript analysis is heuristic and regex-based (no full parser dependency).
- Only files with `.py`, `.js`, `.ts`, `.jsx`, `.tsx` extensions are analyzed.