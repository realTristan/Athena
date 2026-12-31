# Athena

![Athena](https://user-images.githubusercontent.com/75189508/225046146-52c0302a-5e23-4a26-b0ef-06f3515bb78f.png)

Athena is a Discord bot that runs matchmaking for your server. People join a queue, captains pick teams and a map, and Athena keeps track of everyone's elo.

## How it works

1. An admin turns a channel into a lobby with `=lobby add`.
2. Players sign up with `=register`, then use `=join` to queue.
3. When the queue's full, Athena picks two random captains. They take turns picking players with `=pick`, and blue goes first.
4. The blue captain picks a map if map picking is on. If it's off, Athena picks a random one from the pool.
5. After the game, a mod reports the winner. Athena updates everyone's elo, nickname and elo roles.

Every lobby has its own map pool, queue size, party size and elo per win or loss. You can also turn off team picking to get random teams.

## Setup

You'll need:

- Python 3.13 or newer
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- MySQL 8.4 or MariaDB 10.11, or newer

### 1. Create the Discord app

1. Make an app in the [Discord developer portal](https://discord.com/developers/applications).
2. On the **Bot** page, copy the token, then turn on **Server Members Intent** and **Message Content Intent**.
3. On the **OAuth2** page, make an invite link with the `bot` and `applications.commands` scopes.
4. Give it these permissions: View Channels, Send Messages, Embed Links, Read Message History, Connect, Manage Channels, Manage Roles and Manage Nicknames.
5. Open the link and add Athena to your server.

Athena can only manage roles and members below its own role, so drag its role above your elo roles and your players.

### 2. Create the database

Use an empty database. Athena makes the tables itself the first time it starts. Tables from the old version won't work with this one.

```sql
CREATE DATABASE athena CHARACTER SET utf8mb4;
CREATE USER 'athena'@'localhost' IDENTIFIED BY 'pick-a-password';
GRANT ALL PRIVILEGES ON athena.* TO 'athena'@'localhost';
```

### 3. Run it

```sh
git clone https://github.com/realTristan/Athena.git
cd Athena
cp .env.example .env
```

Fill in `.env` with your token and database, then start the bot:

```sh
uv run --no-dev python -m athena
```

| Setting | What it is |
| --- | --- |
| `ATHENA_DISCORD_TOKEN` | Your bot token. Keep it private. |
| `ATHENA_DATABASE_URL` | Your database's address. `.env.example` shows the format. |
| `ATHENA_COMMAND_PREFIX` | Optional. `=` by default. |
| `ATHENA_LOG_LEVEL` | Optional. `INFO` by default. |

### 4. Set up your server

1. Use `=modrole set @role` and `=adminrole set @role` to choose who runs things.
2. Go to the channel you want to use and run `=lobby add`.
3. Use `=lobby settings` to change the lobby, and `=addmap` to add maps. Parties are off until you raise the party size there.
4. Use `=lobby panel` if you want a message with Join and Leave buttons.
5. Use `=settings` to pick a match log channel. Every new match gets posted there with buttons to report it.

In `=settings` you can also limit registering to one channel, turn off self-renaming, and give every match its own text and voice channels.

## Commands

Every command works with `=` or as a slash command, so `=join` and `/join` do the same thing. The only one that's different is `=reset @user`, which is `/reset player`. `<this>` is required and `[this]` is optional. `=help` shows the same list in Discord, along with the short versions like `=j` for `=join`.

### Players

| Command | What it does |
| --- | --- |
| `=register [name]` | Sign up |
| `=rename <name>` | Change your name |
| `=stats [@user]` | Show someone's stats, or yours |
| `=leaderboard` | Show the top players |
| `=join` | Join the queue, along with your party if you lead one |
| `=leave` | Leave the queue |
| `=queue` | Show the queue |
| `=pick <@user>` | Pick a player for your team (captains only) |
| `=pickmap <map>` | Pick the map (blue captain only) |
| `=maps` | Show the map pool |
| `=party create` | Make a party |
| `=party invite <@user>` | Invite someone to your party |
| `=party kick <@user>` | Kick someone from your party |
| `=party leave` | Leave your party, or disband it if you're the leader |
| `=party show [@user]` | Show someone's party, or yours |
| `=match show <number>` | Show a match |
| `=lastmatch` | Show the latest match |
| `=recent [amount]` | Show recent matches |
| `=lobby show` | List the server's lobbies |
| `=lobby info` | Show this lobby's settings and maps |
| `=elorole list` | List the elo roles |
| `=help` | Show the commands |

### Mods

| Command | What it does |
| --- | --- |
| `=match report <number> <blue or orange>` | Report who won a match |
| `=match cancel <number>` | Cancel a match |
| `=match undo <number>` | Reopen a finished match and take back its elo |
| `=replace <@old> <@new> <number>` | Swap a player in an ongoing match |
| `=win <@users>` | Give players a win |
| `=lose <@users>` | Give players a loss |
| `=forcejoin <@user>` | Add someone to the queue |
| `=forceleave <@user>` | Take someone out of the queue |
| `=clear` | Clear the queue |
| `=forceregister <@user> [name]` | Sign someone up |
| `=forcerename <@user> <name>` | Change someone's name |
| `=ban <@user> <length> [reason]` | Ban someone from queueing. Lengths look like `30m`, `12h` or `1d12h` |
| `=unban <@user>` | Unban someone |

### Admins

| Command | What it does |
| --- | --- |
| `=settings` | Change the server's settings |
| `=lobby add` | Turn this channel into a lobby |
| `=lobby delete` | Stop using this channel as a lobby |
| `=lobby settings` | Change this lobby's settings |
| `=lobby panel` | Post a queue message with Join and Leave buttons |
| `=addmap <name>` | Add a map to this lobby |
| `=delmap <name>` | Remove a map from this lobby |
| `=set elo <@user> <amount>` | Set someone's elo |
| `=set wins <@user> <amount>` | Set someone's wins |
| `=set losses <@user> <amount>` | Set someone's losses |
| `=reset <@user>` | Reset someone's stats |
| `=reset all` | Reset everyone's stats |
| `=rollback <@user>` | Undo every match a cheater won. Matches they lost still count |
| `=unregister <@user>` | Delete someone's registration and stats |

### Server admins

These need Discord's Administrator permission.

| Command | What it does |
| --- | --- |
| `=modrole set <@role>` | Choose the mod role |
| `=adminrole set <@role>` | Choose the admin role |
| `=regrole set <@role>` | Choose the role people get when they register |
| `=elorole add <@role> <elo>` | Give a role to everyone who reaches this elo |
| `=elorole delete <@role>` | Stop giving out an elo role |

`modrole`, `adminrole` and `regrole` also have `show` and `delete`.

## Good to know

- Queues and parties live in memory, so restarting Athena clears them. Matches, stats, bans and settings are saved.
- Someone's stats are deleted when they leave the server.
- Changing a lobby's elo only affects new matches. Undoing a match takes back exactly what it changed, but it won't push anyone below zero if the lobby has negative elo turned off.

## Development

```sh
uv sync
uv run ruff format
uv run ruff check
uv run mypy
uv run pytest
```

The tests need a local MySQL or MariaDB with a database whose name starts with `athena_test`, and they wipe it. They won't run against anything that isn't local. By default they sign in as `athena` with the password `athena`. Set `ATHENA_TEST_DATABASE_URL` to use something else.

| Folder | What's in it |
| --- | --- |
| `athena/domain` | The rules for queues, parties and elo |
| `athena/database` | The tables and the connection |
| `athena/services` | Everything the bot can do, without the Discord parts |
| `athena/actions` | What happens on Discord after a change, like nicknames, roles and match channels |
| `athena/ui` | Embeds, buttons and menus |
| `athena/cogs` | The commands |

## License

[MIT](https://github.com/realTristan/Athena/blob/master/LICENSE)
