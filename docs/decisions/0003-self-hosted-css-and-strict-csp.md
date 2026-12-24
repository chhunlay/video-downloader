# 0003: Build Tailwind's CSS into the app and use a strict CSP

**Status:** Accepted · 2026-12-24

## Context
The page loaded Tailwind's CDN script, which builds CSS in the browser. That
script ran with full access to the page, so a compromised CDN would control
it, and it prevented a strict Content Security Policy. The page also used 17
inline `onclick` handlers.

## Decision
Build `static/tailwind.css` once with the same Tailwind version (3.4.17) and
serve it from the app, loaded after `style.css` (the order the CDN used).
Buttons use `data-action` attributes and one click listener. Every response
sends a policy with `script-src 'self'`, `style-src 'self'` plus Google
Fonts, `connect-src 'self'` and `frame-ancestors 'none'`, with no
`unsafe-inline`.

## Consequences
- No outside code runs, and injected HTML can't run scripts.
- Screenshots before and after match pixel for pixel, apart from font
  anti-aliasing.
- Changing Tailwind classes means rebuilding the CSS (one `npx` command, in
  the README). Inline `style=` attributes are refused, so styles go in classes.

## Alternatives
- **Keep the CDN with `unsafe-inline`:** a policy that stops almost nothing.
- **Drop Tailwind:** rewriting 100+ elements' classes for no user benefit.
