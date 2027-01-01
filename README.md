English | [日本語](README.ja.md)

# Exocampus

Exocampus turns books into principles. It extracts the claims that authors make and forms them into the principles of [Exocortex](https://github.com/Craftworks/exocortex), which explains how the two repositories and the private Exogram fit together.

## Setup

You need [uv](https://docs.astral.sh/uv/). It installs the right version of Python if you don't have it.

1. In a clone of this repository, install the `exocampus` command:

   ```sh
   uv sync --locked --no-dev
   ```

2. Link the `exocampus` command into a directory on your `PATH`, such as `~/.local/bin`:

   ```sh
   ln -s "$PWD/.venv/bin/exocampus" ~/.local/bin/exocampus
   ```

3. Write the location of your Exogram to `~/.config/exocampus/config.toml`, or to the same path under `$XDG_CONFIG_HOME` if you set it:

   ```toml
   exogram_path = "~/path/to/exogram"
   ```

To infer which level of a table of contents holds the chapters, Exocampus runs [Claude Code](https://code.claude.com/docs/en/overview), which sends the table of contents to Anthropic. Install it and log in to use this. Without it, you choose the level yourself.

After you pull a new version, repeat step 1.

For tab completion, `exocampus --install-completion` edits the configuration of your shell. To set it up yourself, use the script that `exocampus --show-completion` prints.

## Development

Run this once per clone, so that a hook runs type checking and the tests on the host before every push, and stops the push when one of them fails. Git does not enable hooks from a repository by itself.

```sh
git config core.hooksPath .githooks
```

Run type checking and the tests in Docker, as CI does on every pull request:

```sh
docker compose run --build --rm test
```

To run the tests in one file quickly, use the host:

```sh
uv run --locked pytest tests/test_source_add.py
```

Tests run in several processes. To debug with `--pdb`, add `-n 0`, which runs them in one.

To try a command without touching your real Exogram, run it through `scripts/sandbox`. It uses a separate Exogram and data directory in your temporary directory:

```sh
scripts/sandbox source add path/to/book.epub
```

Every run uses the same sandbox and prints its location. To start over, delete that directory.

The conventions for code and tests are in [docs/agents/coding-standards.md](docs/agents/coding-standards.md), and the terms in [GLOSSARY.md](GLOSSARY.md).
