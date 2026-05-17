# Support Ticket Bot

Telegram bot for managing support tickets with forum topics.

## Features

- 📝 Create support tickets from DM
- 📂 Categorize tickets
- ⭐ Rate support quality
- 🤖 Auto-delete closed topics after 24 hours
- 🔧 Admin commands: /done, /close, /closeall

## Setup

### Local

```bash
pip install -r requirements.txt
export BOT_TOKEN="your_token"
export GROUP_CHAT_ID="your_group_id"
python bot.py
```

### Railway

1. Connect your GitHub repo
2. Add environment variables:
   - BOT_TOKEN
   - GROUP_CHAT_ID
3. Deploy

## Commands

**User Commands:**
- `/start` - Start the bot

**Admin Commands (in group):**
- `/done` - Close ticket and ask for rating
- `/close` - Close ticket immediately
- `/closeall` - Close all active tickets
- `/restart` - Restart bot
