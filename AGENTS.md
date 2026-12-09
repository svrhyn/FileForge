# FileForge

FileForge is a media downloader, image/video compressor, quality enhancer, and file converter. Inspect the actual framework and dependencies before making stack-specific decisions; do not assume React.

## Efficient work

- Read only relevant files. Search filenames and symbols with `rg --files` and `rg` before opening specific sections.
- Avoid unnecessary repository-wide scans and repeated reads of unchanged files.
- Make focused changes; do not rewrite working code. Reuse existing components, tools, and dependencies.
- Minimize unnecessary tool calls and lengthy explanations. Keep responses concise while reporting important errors, verification results, and limitations.
- Run targeted tests first; broaden to full suites when the change warrants it.
- Load skills and their reference files only when relevant. Never sacrifice correctness or security to save tokens.

## Skills and design

- Keep Human-Code (`$human-code`) the primary code-quality skill for readable, maintainable implementations.
- Use UI UX Pro Max (`$ui-ux-pro-max`) for visual design decisions. Create a distinctive, consistent system for typography, colors, spacing, and component states; preserve established design decisions.
- Avoid generic AI-style landing pages, excessive gradients, glows, unnecessary cards, and decorative animations.
- Prioritize intuitive navigation and clear upload, processing, result, and download workflows. Ensure responsive layouts, keyboard access, visible focus, accessible labels, contrast, and reduced-motion support.
- Use Playwright (`$playwright`) for affected browser workflows; prefer existing project tests/tools. Verify real buttons, uploads, conversions, and downloadable outputs, including relevant failure states. Do not present mocked processing as working functionality.
- On Windows, the installed Playwright wrapper is `C:/Users/User/.agents/skills/playwright/scripts/playwright_cli.sh`; run it through existing Git Bash. Do not use the upstream example's outdated `.codex/skills` path.
- UI UX Pro Max's local search requires Python 3. Check availability before running it; report a missing runtime rather than inventing search results.

## Scope and safety

- Preserve unrelated FileForge behavior. Add no unrelated dependencies, skills, configuration, or files.
- Check existing skill configurations before changing them; do not reinstall or duplicate skills. Add React Best Practices only after confirming React and checking for overlap.
- Verify installation instructions and sources; ask before executing untrusted installation scripts.
- Do not commit, push, or deploy unless explicitly authorized.
