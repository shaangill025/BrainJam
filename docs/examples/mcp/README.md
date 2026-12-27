# MCP server: examples for Claude Code

These files are examples. `brain` does not install them. Read a file before you use it. Checked on 2026-12-26 with Claude Code 2.1.296 on macOS, with an invented knowledge base and a scripted model.

| File | Content |
|---|---|
| [`read.mcp.json`](read.mcp.json) | Search and read. No learning records |
| [`learn.mcp.json`](learn.mcp.json) | The same, and the tools of a tutor |
| [`only-brain.settings.json`](only-brain.settings.json) | Permissions: the tools of `brain` run without a question. Shell, file and web tools are closed |

## Use one

1. `brain` must be a command in your `PATH`. If it is not, write the complete path in `command`.
2. Start in an empty folder: `claude --strict-mcp-config --mcp-config <path>/read.mcp.json --settings <path>/only-brain.settings.json`

The host starts the server and ends it. Nothing runs after that. Use one profile in one session. Another host needs the same command: `brain mcp --profile read`.

Do not use these files together with the files in [`host-permissions`](../host-permissions/README.md): those close all MCP tools.

## Private texts

By default, the server shows no private text. To permit it for one provider, do both steps:

1. In `brain.toml`: `[mcp]`, and below it `private_providers = ["anthropic"]`
2. In `args` of the server: `"--provider", "anthropic"`

The name is your statement. `brain` cannot see which model the host uses. A call must also ask for private texts, but the model decides this, so permit it only for a session that needs it. If you remove the name from `brain.toml`, it stops at once.

## What this does not do

- It does not stop an injected instruction. It reduces what the instruction can do.
- The server controls only its own tools. If the host also has a shell or file tools, they can read the disk.
- `learn` sends your answers and errors to the model provider. A tutor needs them.
- The skills name commands and not tools. The table in [document 16, section 5](../../16-agent-skills-and-mcp-contracts.md#5-mcp-server) shows which tool belongs to which command. No skill was tested with the server.
