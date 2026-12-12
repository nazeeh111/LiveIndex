# LiveIndex for Vim

The plugin uses Vim's built-in quickfix list. It needs Vim 9 with JSON support and `sha256()`, plus the installed `liveindex` CLI. No editor package manager or network connection is required.

## Install the release

Download the [Vim ZIP](https://github.com/nazeeh111/LiveIndex/releases/download/v0.1.0/liveindex-vim-0.1.0.zip). Extract it as a Vim package in your home directory.

```sh
mkdir -p "$HOME/.vim/pack/liveindex/start/liveindex"
unzip liveindex-vim-0.1.0.zip -d "$HOME/.vim/pack/liveindex/start/liveindex"
```

Start Vim in your project with the Python environment active. Run `:LiveIndexSync .`, then `:LiveIndexHere` with the cursor on a symbol. If you use a custom package path, choose a directory under its `pack/*/start/` tree.

## Try it from source

From a checkout, with the Python environment active, try the plugin in a single session.

```sh
liveindex sync ./examples
vim -Nu NONE -c 'source integrations/vim/plugin/liveindex.vim' -c 'LiveIndexLiteral _before_publish'
```

Select an entry and press Enter. Use `:cnext` and `:cprevious` to navigate. Use `:LiveIndexHere` on a symbol, `:LiveIndexIdentifier clock_drift` for a whole identifier, `:LiveIndexLiteral exact_text` for a literal string or `:LiveIndex clock offset` for hybrid search. `:LiveIndexSync ./docs` reconciles a directory.

Configuration is optional.

```vim
let g:liveindex_executable = '/path/to/venv/bin/liveindex'
let g:liveindex_database = '/path/to/notes.db'
let g:liveindex_model = '/path/to/minilm'
```

By default the CLI is found on PATH and the database is `.liveindex/index.db` under Vim's working directory. Only set the model path for a MiniLM index. Use the workbench for visual indexes and PDF, image or notebook navigation. The plugin currently waits for the command to finish.

When building the list, the plugin checks the SHA-256 of each backing file and skips unsaved buffers and files whose loaded buffer differs from the verified text. Reload a clean stale buffer before repeating the search. It converts character columns to Vim byte columns. The quickfix title includes the revision, ingestion gaps and number of skipped changed locations. Rerun the command if files change while the list is open.

The [editor smoke test](../../tests/vim_smoke.vim) runs in real Vim. It checks navigation in a UTF-8 path fixture, a stale digest and a subsequent sync.
