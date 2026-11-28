 <p align="center">
  <img src="assets/Tixora%20Banner.png" width="80%" alt="Tixora Banner">
</p>

<h1 align="center">Tixora</h1>

<p align="center">
  <strong>Discord Ticket & Support Bot</strong>
</p>

<p align="center">
  A modern and reliable ticket management system built to simplify support operations and improve Discord communities.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img src="https://img.shields.io/badge/Discord.py-2.x-5865F2?style=for-the-badge&logo=discord&logoColor=white">
  <img src="https://img.shields.io/badge/Database-SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white">
</p>

<p align="center">
  <a href="#features">Features</a> •
  <a href="#commands">Commands</a> •
  <a href="#installation">Installation</a> •
  <a href="#configuration">Configuration</a> •
  <a href="#project-structure">Project Structure</a>
</p>

---

## Overview

**Tixora** is a Discord ticket and support bot built with Python and discord.py.

It provides an organized support experience, allowing server members to submit requests through private tickets while giving staff the tools they need to manage conversations efficiently.

With configurable ticket settings, staff controls, transcript generation, and persistent storage, Tixora helps communities maintain a structured and professional support system.

## Features

### Ticket Management
- Private ticket creation.
- Multiple ticket categories.
- Interactive ticket panel.
- Ticket claiming and management.
- Close and reopen tickets.
- Add or remove ticket members.
- Controlled ticket deletion.

### Staff & Permissions
- Configurable support roles.
- Permission-based ticket actions.
- Staff access management.
- Restricted administrative commands.

### Transcripts & Logging
- HTML ticket transcript generation.
- Ticket event logging.
- Persistent ticket records.
- Organized support history.

### Reliability & Security
- SQLite database integration.
- Persistent interactive components.
- Ticket creation rate limiting.
- Input validation.
- Error handling.
- Environment-based configuration.

## Commands

| Command | Description | Access |
|---|---|---|
| `/ticket setup` | Configure the ticket system for your server. | Administrators |
| `/ticket panel` | Display the ticket panel for server members. | Based on bot permissions |

## Preview

<p align="center">
  <img src="assets/Tixora%20Logo.png" width="180" alt="Tixora Logo">
</p>

<p align="center">
  <em>A clean and organized support experience for Discord communities.</em>
</p>

<!-- Add screenshots of your ticket panel and ticket interface here. -->

## Tech Stack

| Technology | Purpose |
|---|---|
| Python | Core programming language |
| discord.py | Discord API integration |
| SQLite | Database management |
| HTML | Ticket transcript generation |
| python-dotenv | Environment configuration |

## Project Structure

```text
Tixora-Ticket-Bot/
│
├── assets/
│   ├── Logo.png
│   ├── Tixora Banner.png
│   └── Tixora Logo.png
│
├── tixora/
│   ├── cogs/
│   │   ├── __init__.py
│   │   ├── configuration.py
│   │   ├── events.py
│   │   └── tickets.py
│   │
│   ├── tickets/
│   │   ├── __init__.py
│   │   ├── modals.py
│   │   ├── service.py
│   │   └── views.py
│   │
│   ├── __init__.py
│   ├── bot.py
│   ├── branding.py
│   ├── config.py
│   ├── database.py
│   ├── embeds.py
│   ├── errors.py
│   ├── permissions.py
│   ├── ratelimit.py
│   ├── responses.py
│   ├── transcript.py
│   └── validation.py
│
├── .env.example
├── .gitignore
├── README.md
├── main.py
└── requirements.txt
```

## Requirements

- Python 3.10 or newer.
- A Discord application and bot token.
- Git.

## Installation

### 1. Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/Tixora-Ticket-Bot.git
cd Tixora-Ticket-Bot
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Create a `.env` file in the root directory using `.env.example` as a template.

```env
DISCORD_TOKEN=your-discord-bot-token-here

DEV_GUILD_ID=

DATABASE_PATH=data/tixora.db
TRANSCRIPT_DIR=data/transcripts

LOG_LEVEL=INFO
```

Replace the placeholder with your actual Discord bot token.

**Never share or upload your `.env` file.**

### 4. Configure Your Discord Bot

Create a bot application through the [Discord Developer Portal](https://discord.com/developers/applications).

Configure the required bot permissions and invite it to your server.

### 5. Run Tixora

```bash
python main.py
```

## Configuration

Tixora uses environment variables for its runtime configuration.

| Variable | Description |
|---|---|
| `DISCORD_TOKEN` | Your Discord bot token. |
| `DEV_GUILD_ID` | Optional development server ID. |
| `DATABASE_PATH` | SQLite database file path. |
| `TRANSCRIPT_DIR` | Directory used for ticket transcripts. |
| `LOG_LEVEL` | Logging verbosity level. |

## Security

- Keep your Discord bot token private.
- Never commit `.env` or other secret files.
- Do not upload private databases or ticket transcripts.
- Use `.env.example` as a safe configuration template.
- Grant the bot only the permissions it needs.

## Contributing

Contributions, suggestions, and bug reports are welcome.

1. Fork the repository.
2. Create a feature branch.
3. Make your changes.
4. Submit a Pull Request.

## License

No license has been specified for this project yet.

---

<p align="center">
  <img src="assets/Logo.png" width="65" alt="Tixora Logo">
</p>

<h3 align="center">Tixora</h3>

<p align="center">
  <strong>Better Support. Better Communities.</strong>
</p>

<p align="center">
  Built with Python and discord.py.
</p>
