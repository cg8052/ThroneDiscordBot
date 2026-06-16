import discord
from discord.ext import commands
import logging
from dotenv import load_dotenv
import os
import json

load_dotenv()
token = os.getenv('RAILWAY_TOKEN')

handler = logging.FileHandler(filename='discord.log', encoding='utf-8', mode='w')
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='!', intents=intents)

secret_role = "Gamer"

# Leaderboard structure: { "user_id_string": {"message_score": int, "donation_score": int} }
leaderboard = {}

# Channel to send level up notifications in
MILESTONE_CHANNEL = "🖤⫽chat"

# Role thresholds: (message_points_required, donation_points_required)
# A user earns a role if EITHER their message score OR donation score meets the respective threshold
ROLE_THRESHOLDS = {
    "Saphir": (100, 10),
    "Émeraude": (500, 100),
    "Topaze": (750, 500),
    "Rubis": (2000, 2000),
    "Pezzottaïte": (7500, 5000),
    "Améthyste": (15000, 10000)
}

MILESTONE_MESSAGES = {
    "Saphir": ":blue_heart:   **Aww** ! You've reached the *first* Rank , **Saphir** ! Caught in my web~",
    "Émeraude": ":green_heart:   **Cute** ! You've reached the *second* Rank , **Émeraude** ! Getting attached to me ?",
    "Topaze": ":yellow_heart:  **Adorable**! You've reached the *third* Rank ,  **Topaze** ! Too late to turn back.",
    "Rubis": ":heart:  **Lovely** ! You've reached the *fourth* Rank , **Rubis** ! Wow...devoted aren't you ?",
    "Pezzottaïte": ":pink_heart:  **Disgusting** ! You've reached the *fifth* Rank , **Pezzottaïte** ! You're **that** addicted to me~ ? Aww",
    "Améthyste": ":purple_heart:  **Pathetic** ! You've reached the *sixth* and last Rank , **Améthyste** ! **Mine** forever. Can't run away now."
}

REWARDS_THRESHOLDS = {
    "One Coffee": 10,
    "Few Coffees": 20,
    "Dinner": 30,
    "Nail Salon": 50,
    "Toy": 75,
    "Clothes": 100,
    "Makeup": 200,
    "Lingerie": 300,
    "Massage": 400,
    "Shopping Day": 500,
    "Vacation": 1000,
    "Bird Set": 150,
    "Coat": 250,
    "Reze Statue": 350
}


# -----------------------------
# Load/Save Functions
# -----------------------------
def get_leaderboard_path(guild_id):
    return f"leaderboard_{guild_id}.json"


def load_leaderboard(guild_id):
    global leaderboard
    try:
        with open(get_leaderboard_path(guild_id), "r") as f:
            leaderboard = json.load(f)
            print(f"Loaded leaderboard for guild {guild_id} with {len(leaderboard)} members")
    except FileNotFoundError:
        leaderboard = {}
        print(f"No existing leaderboard found for guild {guild_id}, starting fresh")


def save_leaderboard(guild_id):
    with open(get_leaderboard_path(guild_id), "w") as f:
        json.dump(leaderboard, f, indent=4)


# -----------------------------
# Helper: Add member if missing
# -----------------------------
def ensure_member(member):
    user_id = str(member.id)
    if user_id not in leaderboard:
        leaderboard[user_id] = {"message_score": 0, "donation_score": 0}
    else:
        # Migrate old entries that only have "score"
        if "message_score" not in leaderboard[user_id]:
            leaderboard[user_id]["message_score"] = leaderboard[user_id].get("score", 0)
        if "donation_score" not in leaderboard[user_id]:
            leaderboard[user_id]["donation_score"] = 0


# -----------------------------
# Helper: Get the highest role earned across both scores
# -----------------------------
def get_current_role(user_id):
    data = leaderboard.get(user_id, {})
    message_score = data.get("message_score", 0)
    donation_score = data.get("donation_score", 0)

    current_role_name = None
    for role_name, (msg_threshold, don_threshold) in sorted(ROLE_THRESHOLDS.items(), key=lambda x: x[1][0],
                                                            reverse=True):
        if message_score >= msg_threshold or donation_score >= don_threshold:
            current_role_name = role_name
            break

    return current_role_name


# -----------------------------
# Helper: Update user roles based on score
# -----------------------------
async def update_roles(member, guild):
    user_id = str(member.id)
    if user_id not in leaderboard:
        print(f"[update_roles] {member.name} not in leaderboard, skipping.")
        return

    current_role_name = get_current_role(user_id)
    print(f"[update_roles] {member.name} | current_role: {current_role_name}")

    sorted_roles = sorted(ROLE_THRESHOLDS.keys(), key=lambda x: ROLE_THRESHOLDS[x][0])

    for rank, role_name in enumerate(sorted_roles, start=1):
        role = discord.utils.get(guild.roles, name=role_name)

        if role is None:
            print(f"[update_roles] Role '{role_name}' not found in guild, skipping.")
            continue

        if role_name == current_role_name:
            if role not in member.roles:
                print(f"[update_roles] Adding role '{role_name}' to {member.name}")
                await member.add_roles(role)
                if role_name in MILESTONE_MESSAGES:
                    milestone_msg = MILESTONE_MESSAGES[role_name]

                    channel = discord.utils.get(guild.text_channels, name=MILESTONE_CHANNEL)
                    if channel and channel.permissions_for(guild.me).send_messages:
                        await channel.send(f"{member.mention} {milestone_msg}")
                    else:
                        print(f"[update_roles] Channel #{MILESTONE_CHANNEL} not found or no permissions.")

                    image_path = os.path.join(os.path.dirname(os.path.abspath(get_leaderboard_path(guild.id))), f"{rank}.png")
                    print(f"[update_roles] Looking for image at: {image_path}")

                    try:
                        if os.path.exists(image_path):
                            await member.send(milestone_msg, file=discord.File(image_path))
                        else:
                            print(f"[update_roles] No image at {image_path}, sending text only.")
                            await member.send(milestone_msg)
                    except discord.Forbidden:
                        print(f"[update_roles] Cannot DM {member.name}, DMs disabled.")
            else:
                print(f"[update_roles] {member.name} already has role '{role_name}', skipping.")
        else:
            if role in member.roles:
                print(f"[update_roles] Removing role '{role_name}' from {member.name}")
                await member.remove_roles(role)


# -----------------------------
# Bot Events
# -----------------------------
@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")

    for guild in bot.guilds:
        load_leaderboard(guild.id)
        async for member in guild.fetch_members(limit=None):
            if not member.bot:
                ensure_member(member)
        save_leaderboard(guild.id)

    print("Leaderboard initialized with all members.")


@bot.event
async def on_member_join(member):
    if not member.bot:
        ensure_member(member)
        save_leaderboard(member.guild.id)


@bot.event
async def on_message(message):

    # Award 1 message point for every message sent
    ensure_member(message.author)
    user_id = str(message.author.id)
    if message.author != bot.user:
        leaderboard[user_id]["message_score"] += 1
    save_leaderboard(message.guild.id)
    await update_roles(message.author, message.guild)

    content = message.content.lower()
    if "check it out at https://throne.com/officialgoddessmyra/wishlist" in content:
        print(f"{content}'.")
        amount = None
        matched_reward = None
        for reward_name, reward_value in REWARDS_THRESHOLDS.items():
            if reward_name.lower() in content:
                amount = reward_value
                matched_reward = reward_name
                break

        bot_channel = discord.utils.get(message.guild.text_channels, name="bot-logs")

        if amount is None:
            if bot_channel:
                await bot_channel.send("⚠️ Could not match a reward in this message.")
            await bot.process_commands(message)
            return

        # Extract target user
        if message.mentions:
            target = message.mentions[0]
        else:
            target = None
            for word in message.content.split():
                clean_word = word.replace("*", "").strip()
                member = discord.utils.get(message.guild.members, name=clean_word)
                if member is None:
                    member = discord.utils.get(message.guild.members, display_name=clean_word)
                if member is not None:
                    target = member
                    break

        if target is None:
            if bot_channel:
                await bot_channel.send("⚠️ Could not find the target user.")
            await bot.process_commands(message)
            return

        # Update donation score
        ensure_member(target)
        target_id = str(target.id)
        leaderboard[target_id]["donation_score"] += amount
        save_leaderboard(message.guild.id)

        await update_roles(target, message.guild)

        channel = discord.utils.get(message.guild.text_channels, name=MILESTONE_CHANNEL)
        if channel:
            await channel.send(
                f"{target.mention} gifted **{matched_reward}** — +**{amount}** donation points added! 🎉"
            )

    await bot.process_commands(message)


# -----------------------------
# Commands
# -----------------------------
@bot.command()
@commands.has_any_role("Useless Mods", "Your Goddess", "Systems Operator")
async def add_score(ctx, member: discord.Member, amount: int, score_type: str = "donation"):
    """Add points to a user's score. Usage: !add_score @user <amount> [message|donation]"""
    user_id = str(member.id)
    ensure_member(member)

    score_type = score_type.lower()
    if score_type == "message":
        leaderboard[user_id]["message_score"] += amount
        label = "message"
    else:
        leaderboard[user_id]["donation_score"] += amount
        label = "donation"

    save_leaderboard(ctx.guild.id)
    await update_roles(member, ctx.guild)
    bot_channel = discord.utils.get(ctx.guild.text_channels, name="bot-logs")
    await bot_channel.send(
        f"Added **{amount}** {label} points to {member.mention}. "
        f"(Messages: **{leaderboard[user_id]['message_score']}** | Donations: **{leaderboard[user_id]['donation_score']}**)"
    )


@bot.command()
@commands.has_any_role("Useless Mods", "Your Goddess", "Systems Operator")
async def set_score(ctx, member: discord.Member, amount: int, score_type: str = "donation"):
    """Set a user's score. Usage: !set_score @user <amount> [message|donation]"""
    user_id = str(member.id)
    ensure_member(member)

    score_type = score_type.lower()
    if score_type == "message":
        leaderboard[user_id]["message_score"] = amount
        label = "message"
    else:
        leaderboard[user_id]["donation_score"] = amount
        label = "donation"

    save_leaderboard(ctx.guild.id)
    await update_roles(member, ctx.guild)
    bot_channel = discord.utils.get(ctx.guild.text_channels, name="bot-logs")
    await bot_channel.send(
        f"Set {member.mention}'s {label} score to **{amount}**. "
        f"(Messages: **{leaderboard[user_id]['message_score']}** | Donations: **{leaderboard[user_id]['donation_score']}**)"
    )


@bot.command()
@commands.has_any_role("Useless Mods", "Your Goddess", "Systems Operator")
async def remove_score(ctx, member: discord.Member, amount: int, score_type: str = "donation"):
    """Remove points from a user's score. Usage: !remove_score @user <amount> [message|donation]"""
    user_id = str(member.id)
    ensure_member(member)

    score_type = score_type.lower()
    if score_type == "message":
        leaderboard[user_id]["message_score"] = max(0, leaderboard[user_id]["message_score"] - amount)
        label = "message"
    else:
        leaderboard[user_id]["donation_score"] = max(0, leaderboard[user_id]["donation_score"] - amount)
        label = "donation"

    save_leaderboard(ctx.guild.id)
    bot_channel = discord.utils.get(ctx.guild.text_channels, name="bot-logs")
    await bot_channel.send(
        f"Removed **{amount}** {label} points from {member.mention}. "
        f"(Messages: **{leaderboard[user_id]['message_score']}** | Donations: **{leaderboard[user_id]['donation_score']}**)"
    )


@add_score.error
@set_score.error
@remove_score.error
async def admin_command_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("❌ You need administrator permissions to use this command.")


@bot.command()
async def get_score(ctx, member: discord.Member = None):
    """Returns the score of a user. Usage: !get_score [@user]"""
    target = member or ctx.author
    user_id = str(target.id)

    if user_id not in leaderboard:
        bot_channel = discord.utils.get(ctx.guild.text_channels, name="bot-logs")
        await bot_channel.send(f"{target.mention} has no score yet.")
        return

    msg_score = leaderboard[user_id].get("message_score", 0)
    don_score = leaderboard[user_id].get("donation_score", 0)
    await ctx.send(
        f"{target.mention} — 💬 **{msg_score}** message points | 🎁 **{don_score}** donation points"
    )


@bot.command()
async def get_level(ctx, member: discord.Member = None):
    """Returns the current level of a user. Usage: !get_level [@user]"""
    target = member or ctx.author
    user_id = str(target.id)

    if user_id not in leaderboard:
        await ctx.send(f"{target.mention} has no score yet.")
        return

    msg_score = leaderboard[user_id].get("message_score", 0)
    don_score = leaderboard[user_id].get("donation_score", 0)

    # Find the highest threshold reached by either score
    current_level = None
    for role_name, (msg_threshold, don_threshold) in sorted(ROLE_THRESHOLDS.items(), key=lambda x: x[1][0],
                                                            reverse=True):
        if msg_score >= msg_threshold or don_score >= don_threshold:
            current_level = (role_name, msg_threshold, don_threshold)
            break

    # Find the next level
    next_level = None
    for role_name, (msg_threshold, don_threshold) in sorted(ROLE_THRESHOLDS.items(), key=lambda x: x[1][0]):
        if msg_score < msg_threshold and don_score < don_threshold:
            next_level = (role_name, msg_threshold, don_threshold)
            break

    if current_level is None:
        next_name, next_msg, next_don = next_level
        await ctx.send(
            f"{target.mention} is not yet ranked.\n"
            f"💬 **{max(0, next_msg - msg_score)}** message points or 🎁 **{max(0, next_don - don_score)}** donation points needed to reach **{next_name}**!"
        )
    elif next_level is None:
        await ctx.send(
            f"{target.mention} is at the max level: 🏆 **{current_level[0]}**!\n"
            f"💬 Message points: **{msg_score}** | 🎁 Donation points: **{don_score}**"
        )
    else:
        next_name, next_msg, next_don = next_level
        await ctx.send(
            f"{target.mention} — current level: ⭐ **{current_level[0]}**\n"
            f"💬 Message points: **{msg_score}** | 🎁 Donation points: **{don_score}**\n"
            f"📈 **{max(0, next_msg - msg_score)}** message points or **{max(0, next_don - don_score)}** donation points needed to reach **{next_name}**!"
        )


@bot.command()
async def show_leaderboard(ctx, leaderboard_type: str = "combined"):
    """Displays the top 10 users on the leaderboard. Usage: !show_leaderboard [message|donation|combined]"""
    load_leaderboard(ctx.guild.id)

    if not leaderboard:
        await ctx.send("The leaderboard is empty!")
        return

    leaderboard_type = leaderboard_type.lower()

    if leaderboard_type == "message":
        sorted_lb = sorted(leaderboard.items(), key=lambda x: x[1].get("message_score", 0), reverse=True)
        title = "**🏆 Message Leaderboard 🏆**\n"
    elif leaderboard_type == "donation":
        sorted_lb = sorted(leaderboard.items(), key=lambda x: x[1].get("donation_score", 0), reverse=True)
        title = "**🏆 Donation Leaderboard 🏆**\n"
    else:
        sorted_lb = sorted(
            leaderboard.items(),
            key=lambda x: x[1].get("message_score", 0) + 10*x[1].get("donation_score", 0),
            reverse=True
        )
        title = "**🏆 Leaderboard 🏆**\n"

    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = [title]

    for rank, (user_id, data) in enumerate(sorted_lb[:10], start=1):
        member = ctx.guild.get_member(int(user_id))
        name = member.display_name if member else f"Unknown User ({user_id})"
        medal = medals.get(rank, f"`#{rank}`")
        msg_score = data.get("message_score", 0)
        don_score = data.get("donation_score", 0)
        total = msg_score + don_score
        lines.append(f"{medal} **{name}** — 💬 {msg_score} | 🎁 ${don_score}")

    await ctx.send("\n".join(lines))


bot.run(token, log_handler=handler, log_level=logging.DEBUG)
