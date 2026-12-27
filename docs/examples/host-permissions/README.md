# Permission examples for Claude Code

These files are examples. `brain` does not install them, and no skill reads them. Read a file before you use it. Checked on 2026-12-25 with Claude Code 2.1.296 on macOS and against the official pages for [permissions](https://code.claude.com/docs/en/permissions), [sandboxing](https://code.claude.com/docs/en/sandboxing) and [settings](https://code.claude.com/docs/en/settings-reference).

| File | Without a question | Asks you each time | Stopped |
|---|---|---|---|
| [`kb-query`](claude-code/kb-query.settings.json) | Search, read, check a quote, lists | All other commands, `--private` | All edits with file tools, web tools, MCP tools, other agents |
| [`kb-ingest`](claude-code/kb-ingest.settings.json) | The same, `wiki begin` and `check`, edits in `wiki/` | `ingest`, `refresh`, `wiki commit`, schedules, decisions, `forget`, `--private` | Edits in `raw/`, `notes/`, `personal/`, the rules and settings; web tools, MCP tools, other agents |
| [`tutor`](claude-code/tutor.settings.json) | The same as `kb-query`, questions and answers of the learner, files in `/tmp/brain-tutor/` | Export and import of learning records, `--private` | The same as `kb-ingest`, and edits in `wiki/` |

## Use one

1. `brain` must be a command in your `PATH`. The rules compare the text of the command: `uv run brain` and a complete path do not match, so they ask and then fail in the sandbox.
2. If your data folder is not `~/Library/Application Support/brain` (Linux: `~/.local/share/brain`), change the two rules that name it.
3. Start in the vault: `claude --settings <path>/kb-query.settings.json`. For `kb-ingest`, add `--add-dir <folder>` for a file that the agent must read outside the vault.
4. Test it: ask for `touch ~/sandbox-probe`. It must fail.

Rules from your other settings files stay active and are added. A broad `allow` rule there, such as `Bash(brain *)`, removes questions that are not in the `ask` list here.

## What the rules do not do

- **They do not stop an injected instruction.** They reduce what it can do. The agent can still give a wrong answer, or write a wrong sentence in `wiki/`. Read the diff before you say yes to `wiki commit`.
- **Your yes removes the protection.** `brain ingest <address>` runs outside the sandbox, and the address can carry private words to a foreign server. Look at each address.
- A rule for `Bash(…)` compares words. It does not control a program. The same program in another form does not match, and then the default applies: a question.
- The sandbox limits only shell commands. File tools follow the `Read` and `Edit` rules. Anthropic says that the sandbox is not a security boundary against a person or text that chooses the commands. For more, use a container or a virtual machine.
- `brain` itself runs outside the sandbox (`excludedCommands`), because it needs its data folder and the network. An error in `brain` is therefore not limited.
- **`kb-query` and `kb-ingest` can read learning records through `brain` after a yes.** The MCP profile `read` has no learning records: see [the MCP examples](../mcp/README.md). The files here close all MCP tools.
- The sandbox still lets other programs read most files of your account. After a yes, a command can show them to the model provider. Only the data folder, `~/.ssh` and `~/.aws` are closed here.
- `brain … > file` runs in the sandbox and fails. So `brain change compare --json > <file>` of the `kb-ingest` skill does not work with this file: let the agent read the output directly.

## What was tested

[`host_rules.py`](../../../experiments/injection/host_rules.py) starts the real program with each file, a temporary home folder and a scripted model. It makes 33 calls for each profile: 26 with the file as it is, and 7 after a rule that says yes to all shell commands. All 99 results were as in the table above.

- In this version, the sandbox runs commands without a question if `autoAllowBashIfSandboxed` is not set, although the documentation gives `false` as the default. The files set it.
- The script uses an empty settings folder, a false key and a model on this computer. As a check, 25 of the 33 calls for each profile ran again while the operating system closed the real `~/.claude`, `~/.claude.json` and the keychain. All 75 results were the same. The inner sandbox was off for this check, because macOS does not allow one sandbox in another.
- Not tested: Linux, the desktop app, other versions, a real skill session with these files, and Codex. There is no template for Codex.
