# Coding Standards

## Layout and dependencies

```
src/exocampus/
├── main.py        entry point: the app, which registers each noun and shows a CuratorError
├── <noun>/        one package per noun, such as source/
│   ├── command.py the commands of that noun
│   └── *.py       the modules the commands use
├── config.py
└── errors.py
scripts/           commands used only in development
tests/
```

Dependencies point one way: `main` → `<noun>/command.py` → the other modules. Only `main` and `command.py` import typer, except that a module whose job is to talk to the curator on the screen may do so too. The modules that read, divide, convert, compare and store take and return plain values.

Create a module in the ticket that first needs it. The plan for a module that does not exist yet is in the parent spec of the ticket you are working on. Once a module exists, its signatures and docstrings are the source of truth.

## Adding a command

Commands are named noun first, then verb: `exocampus source add`.

1. For a new verb, add a function with `@app.command()` to `<noun>/command.py`. Its docstring is the help text.
2. For a new noun, create the package in the same shape as `source/`, and register it in `main.py` with one `app.add_typer(...)` line.
3. When the curator can fix the cause of a failure, raise `CuratorError` with what went wrong, where, and what to do next. The app in `main.py` prints it to stderr and exits with 1, in the tests as in the installed command. Let every other exception propagate: a traceback marks a bug in the tool.
4. Write results to stdout, and errors, warnings and prompts to stderr.

## Names

- Follow PEP 8.
- Name a function after what it does, as a verb phrase: `load_config`, `find_text_difference`.
- For a domain concept, use the term in `GLOSSARY.md`, or in the glossary of Exocortex for the terms that all three repositories share.

## Tests

- Test through the command, run in the test process with `host.run`, and check only what is visible from outside: files, exit status, stdout and stderr. Start a subprocess, which is much slower, only to check the process itself (`host.run_installed`), a screen that needs a terminal (`host.run_in_terminal`), or a script. Also test a module directly, through its public functions, only when it has behaviour that a test cannot trigger through the command, or when its input falls into many cases. Do not test helper functions directly.
- Tests run in parallel, in any order: a test must not depend on another test or share files, ports or other state with it.
- Replace `claude` with a fake one placed first in `PATH`.
- Build every test EPUB for the test, with an invented title and invented text. This repository is public, and the real sources are under copyright: their titles, file names and text stay out of code, tests, commits, issues and pull requests. Describe a real book by its structure, such as "a book without heading tags".

## Other projects' code

Write all code in this repository from your ticket and its parent spec. Code copied or ported from another project stays out, whatever its license. To use another project's code, add it as a library dependency.
