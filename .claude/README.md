# Claude Code Configuration

This directory contains hooks and skills that enhance Claude Code's behavior for this project.

## Contents

- **hooks/** - PowerShell hooks that improve Claude Code on Windows with Git Bash
- **skills/** - Project-specific skills for proxy management

## Skills

### `/make` Skill

A convenience skill for managing the proxy setup using Makefile commands.

**Location**: `.claude/skills/make.md`

**Usage**: `/make [action]`

**Available Actions:**
- `setup`, `start`, `stop`, `test`, `status`
- `enable`, `disable` (Claude Code configuration)
- `list-models`, `list-models-enabled`, `update-model-picker`, `update-config-models`
- `install-hooks`, `install-hooks-global`, `verify-hooks`
- `install-task`, `task-start`, `task-stop`, `task-restart`, `task-status`, `uninstall-task`
- `logs`, `help`

**Example:**
```
/make task-status
/make logs
/make help
```

This skill is project-specific and only available when working in this directory.

---

## Hooks

These hooks address common issues when using Claude Code on Windows:

1. **PowerShell Command Issues**: Git Bash mangles PowerShell commands with quoting/path problems
2. **Backslash Path Problems**: Windows backslash paths don't work correctly in Git Bash  
3. **Glob Tool Reliability**: The Glob tool can timeout or fail silently on Windows
4. **Em-Dash Character Issues**: PowerShell 5.1 cannot parse em-dash (U+2014) in code

## Hook Files

### Bash Hooks (PreToolUse)

**`pre-bash-pwsh-script.sh`**
- Blocks `powershell.exe` usage (Windows PowerShell 5.1)
- Blocks `pwsh -Command` or `pwsh -c` inline execution
- Enforces writing .ps1 files and running with `pwsh -NoProfile -File`

**`pre-bash-backslash.sh`**
- Detects Windows backslash paths (e.g., `C:\\path`)
- Blocks them and suggests forward slash alternatives (e.g., `C:/path`)
- PowerShell handles forward slashes fine on Windows

**`redirect-glob.sh`**
- Intercepts Glob tool usage
- Blocks it and suggests using `fd` command via Bash instead
- Provides equivalent `fd` command examples

### PowerShell Hooks (PostToolUse)

**`check-emdash.ps1`**
- Checks `.ps1` files for em-dash characters (U+2014)
- Excludes scratchpad files and comments
- Blocks edits that introduce em-dash in code
- PowerShell 5.1 cannot parse em-dash in string literals

## Installation

### Global Install (Recommended for All Projects)

To make hooks available globally across all your projects:

```powershell
make install-hooks-global
```

This command will:
- Copy all hook files to `~/.claude/hooks/`
- Configure `~/.claude/settings.json` to use global hooks
- Make bash scripts executable
- Works across **all projects** automatically

**Note**: To update hooks after changes, run `install-hooks-global` again.

### Project-Specific Install

Run from the project root:

```powershell
make install-hooks
```

This command will:
- Verify all hook files exist in `.claude/hooks/`
- Backup your existing `~/.claude/settings.json`
- Configure hooks to reference this project's `.claude/hooks/` directory
- Only works when Claude Code is run from **this project**

### Verify Installation

```powershell
make verify-hooks
```

This will check:
- Hook directory and files exist
- Settings file has hooks configured
- All matchers are properly set up

## Manual Installation

If you prefer to manually configure hooks:

### Global Hooks (All Projects)

1. Copy hook files to `~/.claude/hooks/`:
```powershell
mkdir -p ~/.claude/hooks
cp .claude/hooks/* ~/.claude/hooks/
chmod +x ~/.claude/hooks/*.sh
```

2. Add this to `~/.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "command": "~/.claude/hooks/pre-bash-pwsh-script.sh",
            "timeout": 10
          },
          {
            "type": "command",
            "command": "~/.claude/hooks/pre-bash-backslash.sh",
            "timeout": 10
          }
        ]
      },
      {
        "matcher": "Glob",
        "hooks": [
          {
            "type": "command",
            "command": "~/.claude/hooks/redirect-glob.sh",
            "timeout": 10
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Edit",
        "hooks": [
          {
            "type": "command",
            "command": "pwsh -NoProfile -File ~/.claude/hooks/check-emdash.ps1",
            "timeout": 10
          }
        ]
      },
      {
        "matcher": "Write",
        "hooks": [
          {
            "type": "command",
            "command": "pwsh -NoProfile -File ~/.claude/hooks/check-emdash.ps1",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
```

### Project-Specific Hooks

Add this to `~/.claude/settings.json` for project-specific hooks:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/pre-bash-pwsh-script.sh",
            "timeout": 10
          },
          {
            "type": "command",
            "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/pre-bash-backslash.sh",
            "timeout": 10
          }
        ]
      },
      {
        "matcher": "Glob",
        "hooks": [
          {
            "type": "command",
            "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/redirect-glob.sh",
            "timeout": 10
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Edit",
        "hooks": [
          {
            "type": "command",
            "command": "pwsh -NoProfile -File \"$CLAUDE_PROJECT_DIR/.claude/hooks/check-emdash.ps1\"",
            "timeout": 10
          }
        ]
      },
      {
        "matcher": "Write",
        "hooks": [
          {
            "type": "command",
            "command": "pwsh -NoProfile -File \"$CLAUDE_PROJECT_DIR/.claude/hooks/check-emdash.ps1\"",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
```

## How Hooks Work

### PreToolUse Hooks

These run **before** a tool executes:
- Receive the tool input as JSON on stdin
- Can return JSON to deny/allow/modify the operation
- Used for validation and redirection

### PostToolUse Hooks  

These run **after** a tool executes:
- Receive the tool result as JSON on stdin
- Can validate the result and block if needed
- Used for post-execution checks

### Hook Response Format

Hooks communicate via JSON:

**Deny a tool call:**
```json
{
  "hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "deny",
    "permissionDecisionReason": "Helpful error message here"
  }
}
```

**Block a result:**
```json
{
  "decision": "block",
  "reason": "Error message explaining why"
}
```

## Environment Variables

The hooks use `$CLAUDE_PROJECT_DIR` which is automatically set by Claude Code to the project root directory where `.claude/` exists.

## Dependencies

- **Git Bash**: For running bash hooks
- **PowerShell 7+**: For PowerShell hooks  
- **fd** (recommended): Fast file search tool suggested by redirect-glob hook
- **sed**: For line ending normalization

### Installing fd

Windows (via Chocolatey):
```powershell
choco install fd
```

Windows (via Scoop):
```powershell
scoop install fd
```

Or download from: https://github.com/sharkdp/fd/releases

## Troubleshooting

### Hooks not running

1. Verify hooks are installed:
   ```powershell
   make verify-hooks
   ```

2. Check file permissions (bash scripts must be executable):
   ```bash
   chmod +x .claude/hooks/*.sh
   ```

3. Check line endings (must be LF, not CRLF):
   ```bash
   dos2unix .claude/hooks/*.sh
   # or
   sed -i 's/\r$//' .claude/hooks/*.sh
   ```

### Hook errors in Claude Code

Look for hook output in Claude Code's terminal. Hooks write to stderr for diagnostics.

### Disabling hooks

To temporarily disable hooks, remove or comment out the `"hooks"` section in `~/.claude/settings.json`.

To restore original settings:
```powershell
make claude-disable
```

## References

- Original solution: https://blog.netnerds.net/2026/02/claude-code-powershell-hooks/
- Claude Code hooks documentation: https://docs.anthropic.com/en/docs/claude-code/hooks

## Line Endings

The `.gitattributes` file ensures bash scripts always use Unix line endings (LF):

```
*.sh text eol=lf
```

This prevents line ending issues when running bash scripts on Windows.
