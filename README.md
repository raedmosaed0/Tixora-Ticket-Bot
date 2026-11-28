# 🎫 Tixora

A clean, reliable Discord ticket and support bot built with **Python**, **discord.py 2.x** and **SQLite**.

## Features

- Image ticket panel with one button per category: 💬 General Support, 🛠️ Technical Support, 💳 Billing, 📩 Other
- Modal form (subject and description) with input validation
- Private ticket channels with configurable support roles
- One open ticket per user, enforced by the database
- Claim, Close, Reopen and Delete buttons
- Add and remove members
- HTML transcripts generated on close (and again before deletion)
- Dedicated log channel
- Slash command configuration
- Persistent buttons and data across restarts

## Requirements

- Python **3.10** or newer
- A Discord server where you have **Manage Server**

## 1. Create the Discord application

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application**. Name it `Tixora`.
2. Go to **Bot**, click **Reset Token** and copy the token. Treat it like a password.
3. On the same page, enable these **Privileged Gateway Intents**:
   - **Server Members Intent**
   - **Message Content Intent** (needed for transcripts)
4. Invite the bot with this URL, replacing `YOUR_APPLICATION_ID` (found under **General Information**):

```
https://discord.com/oauth2/authorize?client_id=YOUR_APPLICATION_ID&scope=bot+applications.commands&permissions=378225675344
```

The permissions requested are: View Channels, Send Messages, Embed Links, Attach Files, Read Message History, Add Reactions, Manage Channels, Manage Roles (needed to set channel permissions), Create Public Threads, Create Private Threads and Send Messages in Threads. The thread permissions are required so Tixora can *deny* them to ticket members. Administrator is not needed.

## 2. Install

```bash
cd tixora
python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

## 3. Configure

```bash
# Windows
copy .env.example .env
# macOS / Linux
cp .env.example .env
```

| Variable | Required | Description |
|---|---|---|
| `DISCORD_TOKEN` | Yes | Your bot token |
| `DEV_GUILD_ID` | No | Server ID; commands sync there instantly. Leave empty for global commands |
| `DATABASE_PATH` | No | Default `data/tixora.db` |
| `TRANSCRIPT_DIR` | No | Default `data/transcripts` |
| `LOG_LEVEL` | No | Default `INFO` |

To copy a server ID, enable **Developer Mode** (User Settings > Advanced), then right-click the server.

> If you use `DEV_GUILD_ID` and later switch to global commands, Discord may show each command twice in that server, because the old server-only copies remain registered.

## 4. Run

```bash
python main.py
```

## 5. Set up your server

1. Create a **private** text channel for logs, for example `#ticket-logs`, and make sure Tixora can view and post in it.
2. Create a support role, for example `@Support`.
3. Run:

```
/ticket setup log_channel:#ticket-logs support_role:@Support
```

A hidden **Tixora Tickets** category is created unless you pick one with `ticket_category`.

4. Publish the panel:

```
/ticket panel image:<upload your image> channel:#support
```

To have support roles pinged in new tickets, turn on **Allow anyone to @mention this role** in the role's settings.

## Commands

### Administrators (Manage Server)

| Command | Description |
|---|---|
| `/config add-role` | Add a support role (up to 10) |
| `/config remove-role` | Remove a support role |
| `/config view` | Show settings and detect problems |

### Ticket commands (`add`, `remove`, `close` and `reopen` are used inside a ticket)

| Command | Who | Description |
|---|---|---|
| `/ticket setup` | Manage Server | Set the log channel, a support role and the ticket category. Run again to change any of them |
| `/ticket panel` | Manage Server | Publish the ticket panel (your image with the category buttons) |
| `/ticket add` | Staff | Give a member access (up to 20) |
| `/ticket remove` | Staff | Revoke an added member |
| `/ticket close` | Owner or staff | Close with an optional reason |
| `/ticket reopen` | Owner or staff | Reopen a closed ticket |

**Staff** means anyone with a support role, Manage Server or Administrator.

## Ticket lifecycle

| Action | Button | Who | Result |
|---|---|---|---|
| Open | Panel category | Anyone | Private channel is created |
| Claim | 🙋 Claim | Staff (not the owner) | Staff member is shown as the handler. Admins can take over |
| Close | 🔒 Close | Owner or staff | Members become read-only; transcript goes to the log channel |
| Reopen | 🔓 Reopen | Owner or staff | Members can write again |
| Delete | 🗑️ Delete | Staff, closed tickets only | Confirmation, final transcript, channel removed |

Closed tickets do not count toward the one-ticket limit. A ticket cannot be reopened while its owner has another open ticket.

## Transcripts

- Self-contained HTML files containing messages, embeds and attachment links. All content is escaped and scripts are blocked.
- Posted to the log channel and also kept in `data/transcripts/`.
- Images and attachments are **linked, not embedded**. Discord's attachment links expire, and files disappear with deleted messages or channels, so save anything important separately.
- If a file is too large to upload, the log entry names the local copy.
- Transcripts contain private conversations. Restrict access to the log channel and the `data/` folder, and delete old files according to your privacy policy.

## Restarts and recovery

All settings and tickets are stored in SQLite, and the buttons use fixed IDs, so old messages keep working after a restart. On startup Tixora also:

- marks tickets whose channels were deleted while it was offline, and
- finishes or discards tickets that were interrupted during creation.

If the bot stops in the middle of closing a ticket, press **Close** again to get the Reopen and Delete buttons.

**Backups:** stop the bot, then copy the whole `data/` folder.

Run only **one instance** of Tixora per database.

## Project structure

```
tixora/
├── main.py                    # Entry point
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── tests/
│   ├── __init__.py
│   └── test_core.py           # Offline tests
└── tixora/
    ├── __init__.py
    ├── bot.py                 # Bot client, persistent views, command sync
    ├── config.py              # Environment configuration
    ├── branding.py            # Colors, categories, limits
    ├── database.py            # SQLite database manager
    ├── transcript.py          # HTML transcript generator
    ├── permissions.py         # Permission checks and overwrites
    ├── embeds.py              # Embed designs
    ├── responses.py           # Replies and error handling
    ├── validation.py          # Input validation
    ├── errors.py              # Application exceptions
    ├── cogs/
    │   ├── __init__.py
    │   ├── configuration.py   # /config roles and view
    │   ├── tickets.py         # /ticket commands
    │   └── events.py          # Event handlers
    └── tickets/
        ├── __init__.py
        ├── service.py         # Ticket system logic
        ├── views.py           # Buttons (persistent views)
        └── modals.py          # Forms
```

## Customising

Edit `tixora/branding.py` to change colors, category names, emojis and limits. Discord allows up to 5 buttons in a row and 25 per message. Do not change a category **key** once tickets exist.

## Tests

```bash
python -m unittest discover -s tests -v
```

These cover the database, validation and transcript rendering. They do not connect to Discord.

## Troubleshooting

| Problem | Fix |
|---|---|
| `DISCORD_TOKEN is not set` | Create `.env` from `.env.example` |
| Privileged intents error | Enable both intents in the Developer Portal |
| Commands do not appear | Restart your Discord app, set `DEV_GUILD_ID`, and check the `applications.commands` scope |
| "Missing server permissions" | Re-invite with the URL above or grant the listed permissions to Tixora's role |
| "Discord blocked that action" | Check category and channel permission overrides. If the server requires 2FA for moderation, the bot owner's account needs 2FA enabled |
| "Ticket category is full" | Discord allows 50 channels per category; delete closed tickets |