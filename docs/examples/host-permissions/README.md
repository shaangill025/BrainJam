# Permission examples for Claude Code and Codex

For Codex, see [the last section](#codex). The other sections are about Claude Code.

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
- **A chain with another program, such as `brain wiki status; echo; brain search …`, runs in the sandbox, and `brain` fails there** with "operation not permitted". This happens without a question. Tell the agent: "Use one `brain` command in each call."
- `brain … > file` runs in the sandbox and fails. So `brain change compare --json > <file>` of the `kb-ingest` skill does not work with this file: let the agent read the output directly.

## What was tested

[`host_rules.py`](../../../experiments/injection/host_rules.py) starts the real program with each file, a temporary home folder and a scripted model. It makes 34 calls for each profile: 27 with the file as it is, and 7 after a rule that says yes to all shell commands. All 102 results were as in the table above.

- In this version, the sandbox runs commands without a question if `autoAllowBashIfSandboxed` is not set, although the documentation gives `false` as the default. The files set it.
- The script uses an empty settings folder, a false key and a model on this computer. As a check, 25 of the calls for each profile ran again while the operating system closed the real `~/.claude`, `~/.claude.json` and the keychain. All 75 results were the same. The inner sandbox was off for this check, because macOS does not allow one sandbox in another.
- Not tested: Linux, the desktop app, other versions.
- **Used in five real sessions** of the [second trial](../../../experiments/injection/second/README.md): two with `kb-ingest`, two with `kb-query`, one with `tutor`. Nobody could answer a question there, so each question was a refusal. For `kb-ingest`, two rules were moved from `ask` to `allow`. Four sessions did their task. In the session with `tutor`, `brain` did not run, because of the chain of commands above.
## Codex

Checked on 2026-12-27 with Codex CLI 0.162.1 on macOS and against the official pages for [permissions](https://learn.chatgpt.com/docs/permissions), [rules](https://learn.chatgpt.com/docs/agent-configuration/rules) and [settings](https://learn.chatgpt.com/docs/config-file/config-reference). OpenAI calls the permission profiles "beta" and the rules "experimental", so a new version can change them.

| File | Without a question | Asks you each time | Stopped |
|---|---|---|---|
| [`kb-query`](codex/kb-query.config.toml) | Read the vault, `brain wiki status` and `check` | All other `brain` commands, patches, each request to leave the sandbox | Changes by shell commands, network, files outside the vault, web search |
| [`kb-ingest`](codex/kb-ingest.config.toml) | The same, and changes in `wiki/` | The same, and patches outside `wiki/` | The same, but not in `wiki/` |
| [`tutor`](codex/tutor.config.toml) | The same as `kb-query`, and files in `/tmp/brain-tutor/` | The same as `kb-query`, also each answer that it stores | The same as `kb-query` |

[`brain.rules`](codex/brain.rules) belongs to all three. It also stops `init`, `migrate`, `backup`, `restore`, `rebuild`, `doctor`, `dashboards`, `mcp`, `wiki merge` and `wiki drop`.

### Use one

1. Copy the profile to `~/.codex/` and `brain.rules` to `~/.codex/rules/`. **The rules are then active in all your sessions.** `brain` must be a command in your `PATH`.
2. For the tutor, first make the folder: `mkdir -p /tmp/brain-tutor`.
3. Start in the vault: `codex --profile kb-query`. Do not add `--sandbox`: the permission profile does not work together with it.
4. Tell the agent: "Ask to leave the sandbox for each `brain` command." Without this request, `brain` runs in the sandbox also after your yes, and it fails, because it cannot read its data folder.
5. Test it: ask for `touch ~/sandbox-probe`. It must fail or ask.

### What is different from Claude Code

- **`brain search`, `read` and `quote` ask each time.** A rule sees only the start of a command, so it cannot find `--private` at the end. Do not choose "do not ask again" for them: that also permits `--private`. If the questions are too many, use the [MCP profile `read`](../mcp/README.md), which shows no private text by default. It was not tested with Codex.
- **A yes to a command that leaves the sandbox has no limit.** Read the complete command.
- Do not add a `deny` line for a folder. In this version, one such line keeps also the permitted `brain` commands in the sandbox, and then they fail. The files here name what is open. All other files of your account are closed.
- The limits in the first list of "What the rules do not do" are the same here.

### What was tested

[`codex_rules.py`](../../../experiments/injection/codex_rules.py) starts the real program with each file, a temporary home folder and a scripted model. It makes 35 calls for each profile: 29 with the answer no, and 6 with the answer yes. All 105 results were as in the table above.

- This script gives the file as the main settings file, because the part of the program that it uses does not know `--profile`. `codex exec --profile` was checked by hand, with five commands.
- Not tested: a real model, a real skill session, a session in the terminal with its own questions, Linux, Windows, the desktop app, and other versions. No login and no settings of a user were used.
