# Architecture and data

[Overview](../README.md) · [دستورها](commands.md) · [راهنمای فارسی](README.fa.md)

One Python process runs Telegram polling and scheduled jobs. Both use the same group settings and SQLite connection. Run one instance for each bot token and database. A second process would have separate caches, timers and pending confirmations.

```mermaid
flowchart LR
    T[Telegram updates] --> G[Check group approval and freshness]
    G --> M[Moderation]
    M --> C[Command router]
    C --> F[Community tools]
    F --> I[Optional providers]
    M --> R[Rule engine]
    C --> R
    M --> A[Moderation actions]
    C --> A
    A --> B[Telegram Bot API]
    A --> D[(SQLite)]
    F --> D
    J[Scheduled jobs] --> D
    J --> B
```

## From message to decision

1. [app.py](../mohseni/app.py) sets the group context for each update. An owner can approve a group from the invitation flow or by interacting in the group. Removing the bot revokes approval. The scheduler skips unapproved chats.
2. [rules.py](../mohseni/moderation/rules.py) selects the strongest matching content lock, then checks the word filters if no lock applies. The `/preview` command calls this decision function with a temporary text message and the saved group settings. Attachments, Telegram entities, flood history, user privileges and membership require live context.
3. [registry.py](../mohseni/registry.py) collects slash commands and Persian aliases. The router checks longer aliases first. Destructive commands such as kick and mute validate the argument string. Kick, Telegram undo and profile erasure use an expiring confirmation tied to one person and group.
4. [actions.py](../mohseni/moderation/actions.py) records restriction outcomes. Undo selects the latest successful mute or ban that still has an active local restriction. It issues the inverse Telegram action and logs a new event. Unmuting uses current group permissions. Undo cannot recover deleted messages, restore individual permission overrides or rejoin a removed member. Changes made independently in Telegram can make the local record stale.

## Access and operations

- Numeric bot owners have global privileges. For other users, privileged commands check the administrator list and the required permission. Sender-chat messages cannot issue moderation commands. Telegram must also grant the bot its own permissions.
- Admins can use `/audit` in the group to receive matching moderation records privately. The audit log records bot actions and covers selected moderation events.
- SQLite uses write-ahead logging. Stop the bot before backing up or restoring the database. Keep any adjacent WAL files together with the database. Test an upgrade on a copy. To roll back, restore the previous code and pre-upgrade database together.
- [Schema migrations](../mohseni/storage/db.py) use SQLite user_version. Version 1 copies group nicknames and isolates legacy birthdays and genders with no group identifier. AI and birthday announcements are reset to off. Version 2 adds audit storage and indexes. Startup rejects newer versions. No migration grants group approval.

## What stays where

| Location | Data and lifetime |
|---|---|
| SQLite | Telegram identities, group membership and activity, settings, optional profiles, games, pairings and moderation records. There is no general automatic expiration policy for stored records. |
| Optional counters | Word counting saves individual tokens with member IDs and counts. Turning it off stops new counts. Existing words can contain personal details. Daily activity is counted independently. |
| Process memory | For groups with AI enabled, a rolling buffer holds up to ten recent non-command messages, with names and up to 300 text characters each. Disabling AI, revoking approval, confirmed erasure or restarting clears the group's AI buffer. |
| External services | AI replies can send the current prompt and recent context to Gemini or Groq. An admin summary uses recent context and posts the result in the group. Tool requests such as weather or movie searches can also leave the host. |
| Backups and exports | The operator manages any copies separately. Keep exported messages, local sessions, credentials and database snapshots outside distributable archives. |

Use `/mydata` in the group after starting a private chat with the bot. Confirming `/forget` removes the member's group profile, counters, points, pairings and tag-list membership. It also clears their old unscoped birth and gender records. Shared identity information can remain while the user is active in other groups. Moderation records, warnings, Telegram messages, existing backups and provider copies remain. New activity or a later import can recreate records.

## Optional imports

Imports require approval and the group import switch. Use only a group history you are authorized to process. The Telegram document handler accepts a matching Desktop JSON export from an admin with the caption «ایمپورت تاریخچه». Uploading an export in the group exposes its contents to that group.

For a local import, install Telethon separately, configure `TG_API_ID` and `TG_API_HASH`, then run `python -m scripts.import_history "unique group title"`. The importer uses the first matching group and creates a private `scripts/import_session.session` login file. Use a unique title and keep the session private. The importer holds messages in memory and writes identity and activity aggregates in a transaction. It persists per-user word counts only when enabled. Avoid overlapping imports and back up first.

## Verification boundary

The offline suite uses synthetic Telegram updates, temporary databases and mocked provider responses. Before deployment, verify real permissions, callbacks, time zones, provider availability and recovery in a private test group.
