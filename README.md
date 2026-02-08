# code-complexity-analyzer

Analyze Python, JavaScript, and TypeScript code complexity and rank the most complex functions.

## Quick Start

```bash
python scripts/run.py . --top 15 --fail-threshold 25
```

## Prerequisites

- Python 3.9+
- Source files in `.py`, `.js`, `.jsx`, `.ts`, `.tsx`

## Common Usage

```bash
# Analyze specific paths
python scripts/run.py src tests

# JSON output for automation
python scripts/run.py src --json

# CI gate
python scripts/run.py src --fail-threshold 30
```