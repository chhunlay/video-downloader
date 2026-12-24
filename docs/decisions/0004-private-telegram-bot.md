# 0004: The Telegram bot is private by default

**Status:** Accepted · 2026-12-24

## Context
Anyone can find a Telegram bot by its name and message it. Every request
makes the owner's computer download and upload video.

## Decision
The bot answers only user IDs listed in `ALLOWED_USERS`. An empty list lets
nobody in. A stranger's message gets a reply with their own user ID and
instructions, so the owner can add themselves without looking the ID up
elsewhere; a stranger's button press is refused with an alert.

## Consequences
- Secure from the first start, with a one-time step for the owner.
- Updating from an older version, the bot stops answering until the owner
  adds their ID (called out in the changelog).

## Alternatives
- **Allow everyone until a list is set:** easy to forget, and open by default.
- **A password message:** another secret to share and rotate; Telegram's user
  ID is already a reliable identity.
