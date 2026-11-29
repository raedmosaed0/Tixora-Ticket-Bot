 <p align="center">
  <img src="assets/Tixora%20Banner.png" width="100%" alt="Tixora Banner">
</p>

<h1 align="center">Tixora | Discord Ticket Bot</h1>

<p align="center">
  A modern Discord ticket management bot designed for seamless support and efficient ticket handling.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img src="https://img.shields.io/badge/discord.py-2.x-5865F2?style=for-the-badge&logo=discord&logoColor=white">
  <img src="https://img.shields.io/badge/Database-SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white">
</p>

[![animated-line](https://github.com/readme-SVG/animated-line/blob/main/STORAGE/line-svg-7903E9.svg)](https://github.com/readme-SVG/animated-line)

## Overview

**Tixora** is a Discord ticket management bot designed to make server support easier and more organized.

It provides an interactive ticket system where members can contact staff through private channels, while administrators can manage support roles, ticket categories, and staff permissions.

With built-in ticket controls, HTML transcripts, and persistent data storage, Tixora offers a simple and reliable support experience for Discord communities.

## Features

### Ticket Management
- Interactive ticket creation panel.
- Private ticket channels.
- Configurable ticket categories.
- Ticket claiming and management.
- Close and reopen tickets.
- Add or remove members from tickets.
- Controlled ticket deletion.

### Staff Management
- Multiple configurable support roles.
- Role-based ticket permissions.
- Staff ticket management controls.
- Organized support workflow.

### Transcripts & Logging
- Generate HTML ticket transcripts.
- Preserve ticket conversation records.
- Track ticket events and actions.
- Store ticket data using SQLite.

### Performance & Reliability
- Persistent ticket data.
- Interactive Discord UI components.
- Built-in rate limiting.
- Input validation.
- Centralized error handling.
- Configurable logging.

## Commands

| Command | Description |
|:--|:--|
| `/ticket setup` | Configure the ticket system for your server. |
| `/ticket panel` | Display the ticket panel for server members. |

## Tech Stack

<img src="https://skillicons.dev/icons?i=python,sqlite,html,git,github" alt="Technology Stack">

| Technology | Purpose |
|:--|:--|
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
├── LICENSE
├── README.md
├── main.py
└── requirements.txt
```

## Installation

### 1. Clone the Repository

```bash
git clone https://github.com/raedmosaed0/Tixora-Ticket-Bot.git
cd Tixora-Ticket-Bot
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Create a `.env` file in the root directory:

```env
DISCORD_TOKEN=your-discord-bot-token-here

DEV_GUILD_ID=

DATABASE_PATH=data/tixora.db
TRANSCRIPT_DIR=data/transcripts

LOG_LEVEL=INFO
```

> [!IMPORTANT]
> Before running Tixora, make sure your Discord bot token is correctly configured in the environment variables, all required dependencies are installed, and the bot has the necessary permissions and intents enabled in the Discord Developer Portal to create and manage tickets properly.

### 4. Run the Bot

```bash
python main.py
```

## Configuration

Tixora uses environment variables to manage its configuration.

| Variable | Description |
|:--|:--|
| `DISCORD_TOKEN` | Your Discord bot token. |
| `DEV_GUILD_ID` | Optional development server ID. |
| `DATABASE_PATH` | SQLite database location. |
| `TRANSCRIPT_DIR` | Ticket transcript storage directory. |
| `LOG_LEVEL` | Logging level. |

[![animated-line](https://github.com/readme-SVG/animated-line/blob/main/STORAGE/line-svg-7903E9.svg)](https://github.com/readme-SVG/animated-line)

## Developer

<p align="left">
  <a href="https://raed-mosaed.vercel.app/" target="_blank">
    <img src="https://img.shields.io/badge/Developed%20By-Raed%20Mosaed-5865F2?style=for-the-badge&logo=github&logoColor=white" alt="Developed By Raed Mosaed">
  </a>
</p>

## License

This project is distributed under a proprietary license. All rights are reserved by the copyright owner.

> [!WARNING]
> Unauthorized copying, modification, redistribution, or reuse of this project's source code is prohibited without prior written permission. The Tixora name, logo, branding, and visual identity may not be reused or represented as part of modified or redistributed versions.

See the [LICENSE](LICENSE) file for the full license terms.

## Copyright

<p align="left">
  <b>© 2026 Raed Mosaed. All Rights Reserved.</b>
</p>

This project is proprietary. Unauthorized copying, modification, distribution, or reuse of this project's source code is prohibited without prior written permission from the copyright owner.
