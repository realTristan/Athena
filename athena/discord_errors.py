"""The errors a Discord call can raise when it fails."""

import aiohttp
import discord

# OSError covers dropped connections and timeouts, which discord.py lets through.
DISCORD_ERRORS = (discord.HTTPException, aiohttp.ClientError, OSError)
