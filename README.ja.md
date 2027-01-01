[English](README.md) | 日本語

# Exocampus

Exocampus は、本を原則に変えるツールである。著者の主張を取り出し、[Exocortex](https://github.com/Craftworks/exocortex) の原則にまとめる。この2つのリポジトリと非公開の Exogram の関係は、Exocortex で説明している。

## セットアップ

[uv](https://docs.astral.sh/uv/) が必要である。必要な版の Python がなければ、uv が入れる。

1. このリポジトリの clone で、`exocampus` コマンドをインストールする。

   ```sh
   uv sync --locked --no-dev
   ```

2. `~/.local/bin` など、`PATH` にあるディレクトリに、`exocampus` コマンドへのリンクを作る。

   ```sh
   ln -s "$PWD/.venv/bin/exocampus" ~/.local/bin/exocampus
   ```

3. Exogram の場所を `~/.config/exocampus/config.toml` に書く。`$XDG_CONFIG_HOME` を設定している場合は、その下の同じパスに書く。

   ```toml
   exogram_path = "~/path/to/exogram"
   ```

Exocampus は、目次のどの階層が章にあたるかを推定するために [Claude Code](https://code.claude.com/docs/en/overview) を実行する。このとき、Claude Code は目次を Anthropic に送る。推定を使うには、Claude Code をインストールしてログインしておく。Claude Code がなければ、階層は自分で選ぶ。

Exocampus の新しい版を pull したら、手順1をもう一度実行する。

タブ補完を使うには、`exocampus --install-completion` を実行する。実行すると、シェルの設定ファイルが書き換わる。設定ファイルを自分で編集する場合は、`exocampus --show-completion` が表示するスクリプトを使う。

## 開発

clone ごとに一度、次のコマンドを実行する。以後は push のたびに、フックがホストで型検査とテストを実行し、どちらかが失敗すると push を止める。Git は、リポジトリに含まれるフックを自動では有効にしない。

```sh
git config core.hooksPath .githooks
```

型検査とテストは Docker で実行する。CI も、PR ごとに同じコマンドを実行する。

```sh
docker compose run --build --rm test
```

1つのファイルのテストだけを手早く実行するときは、ホストで実行する。

```sh
uv run --locked pytest tests/test_source_add.py
```

テストは複数のプロセスで並列に実行される。`--pdb` でデバッグするときは、1つのプロセスで実行する `-n 0` を付ける。

実際の Exogram に触れずにコマンドを試すには、`scripts/sandbox` を通して実行する。代わりに、一時ディレクトリに作った試用の Exogram とデータディレクトリが使われる。

```sh
scripts/sandbox source add path/to/book.epub
```

サンドボックスは毎回同じもので、その場所は実行のたびに表示される。最初からやり直すには、そのディレクトリを削除する。

コードとテストの規約は [docs/agents/coding-standards.md](docs/agents/coding-standards.md) に、用語の定義は [GLOSSARY.md](GLOSSARY.md) にある。
