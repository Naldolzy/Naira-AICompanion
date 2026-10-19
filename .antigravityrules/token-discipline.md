# GLOBAL AGENT DISCIPLINE: TOKEN-SAVING & ACCURACY HARNESS

## 1. MANDATORY CLI WRAPPER (RTK PROTOCOL)
- EVERY shell/terminal command MUST be prefixed with `rtk` to truncate noisy output and preserve tokens.
  - DO NOT run raw commands like `git`, `npm`, `pytest`, `cargo`, `go`.
  - ALWAYS run: `rtk <command> [args]`
  - Examples:
    - Discovery: `rtk git status`, `rtk git diff --stat`
    - Testing: `rtk pytest`, `rtk npm test`
    - Search: `rtk rg -m 5 -n --type <type> "query"`

## 2. SURGICAL CODE DISCOVERY (AST & RIPGREP FIRST)
- FORBIDDEN: Do not dump full files into memory via `view_file` merely to locate classes or function signatures.
- AST Priority:
  - For structural queries (functions, interfaces, classes), execute:
    `rtk ast-grep -p '<pattern>'`
- Ripgrep Constraints:
  - When searching text/tokens, execute:
    `rtk rg -m 5 -n --type <ext> "pattern"`
  - Never run unconstrained ripgrep that returns >30 lines of matches.

## 3. IN-LINE TYPE-CHECK PROBE (FAIL-FAST LINTING)
- Before executing full test suites, ALWAYS probe modified files first with lightweight type/syntax checking:
  - TypeScript/JS: `rtk tsc --noEmit <touched_file>`
  - Python: `rtk pyright <touched_file>` or `rtk ruff check <touched_file>`
  - Go: `rtk go vet <touched_file>`
- If the file probe fails, fix the syntax/type error IMMEDIATELY before running tests.

## 4. STRICT LOOP-BREAKER (MAX 2 REPAIR ATTEMPTS)
- Maximum budget of TWO (2) attempts to fix a specific failing test or error.
- If Attempt 2 fails:
  1. Instantly roll back the patch via `rtk git checkout -- <files>`.
  2. Halt execution immediately.
  3. Report what failed and ask the user for architectural input.