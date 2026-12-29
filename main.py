import discord
from discord.ext import commands
from discord import app_commands
import logging
from dotenv import load_dotenv
import os
import json
import time
from typing import Optional, Literal

load_dotenv()
token = os.getenv('RAILWAY_TOKEN')

handler = logging.FileHandler(filename='discord.log', encoding='utf-8', mode='w')
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='!', intents=intents)  # prefix kept only so process_commands still works if needed

secret_role = "Gamer"

# Leaderboard structure:
# {
#   "user_id_string": {
#       "message_score": int,        # LIFETIME message points (never reset) - used for /get_score / /show_leaderboard
#       "donation_score": int,       # LIFETIME donation points (never reset)
#       "rank_msg_progress": int,    # message points accumulated toward the NEXT rank (resets/carries over on rank-up)
#       "rank_don_progress": int,    # donation points accumulated toward the NEXT rank (resets/carries over on rank-up)
#       "rank_index": int,           # how many ranks have been achieved (0 = unranked)
#       "last_message_time": float,  # unix timestamp of the last point-earning message (for cooldown)
#   }
# }
leaderboard = {}

# Channel to send level up notifications in
MILESTONE_CHANNEL = "🖤⫽chat"

# Role thresholds: (message_points_required, donation_points_required)
# These are now the amount of points required SINCE THE LAST RANK-UP (not cumulative
# totals), and a user ranks up if EITHER their message progress OR donation progress
# meets the respective threshold for the next rank in line.
ROLE_THRESHOLDS = {
    "Saphir": (100, 10),
    "Émeraude": (500, 90),
    "Topaze": (750, 400),
    "Rubis": (2000, 1500),
    "Pezzottaïte": (7500, 3000),
    "Améthyste": (15000, 5000)
}

# Ranks in ascending order, computed once from ROLE_THRESHOLDS
SORTED_ROLE_NAMES = [name for name, _ in sorted(ROLE_THRESHOLDS.items(), key=lambda x: x[1][0])]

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
# Message point / cooldown config
# -----------------------------
MESSAGE_COOLDOWN_SECONDS = 120   # 1 minute between point-earning messages, per user
MIN_MESSAGE_LENGTH = 5          # messages shorter than this earn 0 points
A_MESSAGE_LENGTH = 100
B_MESSAGE_LENGTH = 500
C_MESSAGE_LENGTH = 1000
D_MESSAGE_LENGTH = 1500
E_MESSAGE_LENGTH = 1900
F_MESSAGE_LENGTH = 2500
G_MESSAGE_LENGTH = 3000
H_MESSAGE_LENGTH = 3500
I_MESSAGE_LENGTH = 3900
J_MESSAGE_LENGTH = 4400


def get_message_points(content: str) -> int:
    """
    Determine how many points a message earns based on its length.
    Add more tiers here if you want finer-grained scaling.
    """
    length = len(content)
    if length < MIN_MESSAGE_LENGTH:
        return 0
    elif length > J_MESSAGE_LENGTH:
        return 80
    elif length > I_MESSAGE_LENGTH:
        return 69
    elif length > H_MESSAGE_LENGTH:
        return 56
    elif length > G_MESSAGE_LENGTH:
        return 46
    elif length > F_MESSAGE_LENGTH:
        return 38
    elif length > E_MESSAGE_LENGTH:
        return 24
    elif length > D_MESSAGE_LENGTH:
        return 16
    elif length > C_MESSAGE_LENGTH:
        return 10
    elif length > B_MESSAGE_LENGTH:
        return 5
    elif length > A_MESSAGE_LENGTH:
        return 3
    else:
        return 2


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
# Helper: Add member if missing / migrate old entries
# -----------------------------
def ensure_member(member):
    user_id = str(member.id)
    if user_id not in leaderboard:
        leaderboard[user_id] = {
            "message_score": 0,
            "donation_score": 0,
            "rank_msg_progress": 0,
            "rank_don_progress": 0,
            "rank_index": 0,
            "last_message_time": 0,
        }
        return

    data = leaderboard[user_id]

    # Migrate very old entries that only had "score"
    if "message_score" not in data:
        data["message_score"] = data.get("score", 0)
    if "donation_score" not in data:
        data["donation_score"] = 0

    # Migrate entries from before the rank-progress rework: figure out how many
    # ranks this user has already earned under the OLD cumulative-threshold system,
    # and seed their rank progress with whatever was left over after those ranks.
    if "rank_index" not in data:
        msg_progress = data["message_score"]
        don_progress = data["donation_score"]
        rank_index = 0
        for role_name in SORTED_ROLE_NAMES:
            msg_threshold, don_threshold = ROLE_THRESHOLDS[role_name]
            if msg_progress >= msg_threshold or don_progress >= don_threshold:
                if msg_progress >= msg_threshold:
                    msg_progress -= msg_threshold
                if don_progress >= don_threshold:
                    don_progress -= don_threshold
                rank_index += 1
            else:
                break
        data["rank_index"] = rank_index
        data["rank_msg_progress"] = msg_progress
        data["rank_don_progress"] = don_progress

    if "rank_msg_progress" not in data:
        data["rank_msg_progress"] = 0
    if "rank_don_progress" not in data:
        data["rank_don_progress"] = 0
    if "last_message_time" not in data:
        data["last_message_time"] = 0


# -----------------------------
# Helper: Get the highest role earned (based on rank_index)
# -----------------------------
def get_current_role(user_id):
    data = leaderboard.get(user_id, {})
    rank_index = data.get("rank_index", 0)
    if rank_index <= 0:
        return None
    return SORTED_ROLE_NAMES[rank_index - 1]


# -----------------------------
# Helper: Check if a user has enough progress to rank up (possibly multiple times)
# -----------------------------
def check_rank_up(user_id):
    """
    Compares the user's rank-progress counters against the threshold for their
    NEXT rank only. On a rank-up, the threshold amount is SUBTRACTED (not zeroed)
    from whichever counter(s) met it, so overflow points carry forward into
    progress toward the following rank. Runs in a loop so a big one-time
    donation (or admin /add_score) can jump someone multiple ranks at once.

    Returns a list of role names newly achieved, in order.
    """
    data = leaderboard[user_id]
    newly_achieved = []

    while True:
        rank_index = data.get("rank_index", 0)
        if rank_index >= len(SORTED_ROLE_NAMES):
            break  # already at max rank

        next_role_name = SORTED_ROLE_NAMES[rank_index]
        msg_threshold, don_threshold = ROLE_THRESHOLDS[next_role_name]

        msg_met = data["rank_msg_progress"] >= msg_threshold
        don_met = data["rank_don_progress"] >= don_threshold

        if not (msg_met or don_met):
            break

        if msg_met:
            data["rank_msg_progress"] -= msg_threshold
        if don_met:
            data["rank_don_progress"] -= don_threshold

        data["rank_index"] = rank_index + 1
        newly_achieved.append(next_role_name)

    return newly_achieved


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

    for rank, role_name in enumerate(SORTED_ROLE_NAMES, start=1):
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

    # Sync slash commands to Discord
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} slash command(s).")
    except Exception as e:
        print(f"Failed to sync slash commands: {e}")


@bot.event
async def on_member_join(member):
    if not member.bot:
        ensure_member(member)
        save_leaderboard(member.guild.id)


@bot.event
async def on_message(message):
    if message.author == bot.user or message.guild is None:
        return

    ensure_member(message.author)
    user_id = str(message.author.id)
    data = leaderboard[user_id]

    now = time.time()
    content_stripped = message.content.strip()
    on_cooldown = (now - data.get("last_message_time", 0)) < MESSAGE_COOLDOWN_SECONDS
    points = get_message_points(content_stripped)
    if message.author.bot:
        points = 0

    if not on_cooldown and points > 0:
        data["message_score"] += points          # lifetime total
        data["rank_msg_progress"] += points       # progress toward next rank
        data["last_message_time"] = now
        check_rank_up(user_id)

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
            return

        # Update donation score
        ensure_member(target)
        target_id = str(target.id)
        leaderboard[target_id]["donation_score"] += amount        # lifetime total
        leaderboard[target_id]["rank_don_progress"] += amount     # progress toward next rank
        check_rank_up(target_id)
        save_leaderboard(message.guild.id)

        await update_roles(target, message.guild)

        channel = discord.utils.get(message.guild.text_channels, name=MILESTONE_CHANNEL)
        if channel:
            await channel.send(
                f"{target.mention} gifted **{matched_reward}** — +**{amount}** donation points added! 🎉"
            )


# -----------------------------
# Slash Commands
# -----------------------------
ADMIN_ROLES = ("Useless Mods", "Your Goddess", "Systems Operator")


@bot.tree.command(name="reset", description="Wipe a user's scores/progress back to 0 and strip all rank roles")
@app_commands.describe(member="The member to reset")
@app_commands.checks.has_any_role(*ADMIN_ROLES)
async def reset(interaction: discord.Interaction, member: discord.Member):
    user_id = str(member.id)
    ensure_member(member)

    leaderboard[user_id]["message_score"] = 0
    leaderboard[user_id]["donation_score"] = 0
    leaderboard[user_id]["rank_msg_progress"] = 0
    leaderboard[user_id]["rank_don_progress"] = 0
    leaderboard[user_id]["rank_index"] = 0
    leaderboard[user_id]["last_message_time"] = 0

    save_leaderboard(interaction.guild.id)
    # current_role_name will now be None, so this strips every rank role from the member
    await update_roles(member, interaction.guild)

    bot_channel = discord.utils.get(interaction.guild.text_channels, name="bot-logs")
    if bot_channel:
        await bot_channel.send(f"🔄 Reset {member.mention}'s scores and ranks to 0.")

    await interaction.response.send_message(
        f"🔄 Reset {member.mention}'s scores and ranks to 0.", ephemeral=True
    )


@bot.tree.command(name="add_score", description="Add points to a user's score")
@app_commands.describe(
    member="The member to add points to",
    amount="Number of points to add",
    score_type="Whether to add message or donation points"
)
@app_commands.checks.has_any_role(*ADMIN_ROLES)
async def add_score(
    interaction: discord.Interaction,
    member: discord.Member,
    amount: int,
    score_type: Literal["message", "donation"] = "donation",
):
    user_id = str(member.id)
    ensure_member(member)

    if score_type == "message":
        leaderboard[user_id]["message_score"] += amount
        leaderboard[user_id]["rank_msg_progress"] += amount
        label = "message"
    else:
        leaderboard[user_id]["donation_score"] += amount
        leaderboard[user_id]["rank_don_progress"] += amount
        label = "donation"

    check_rank_up(user_id)
    save_leaderboard(interaction.guild.id)
    await update_roles(member, interaction.guild)

    msg = (
        f"Added **{amount}** {label} points to {member.mention}. "
        f"(Messages: **{leaderboard[user_id]['message_score']}** | Donations: **{leaderboard[user_id]['donation_score']}**)"
    )
    bot_channel = discord.utils.get(interaction.guild.text_channels, name="bot-logs")
    if bot_channel:
        await bot_channel.send(msg)

    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="set_score", description="Set a user's score to an exact value")
@app_commands.describe(
    member="The member whose score to set",
    amount="New score value",
    score_type="Whether to set message or donation points"
)
@app_commands.checks.has_any_role(*ADMIN_ROLES)
async def set_score(
    interaction: discord.Interaction,
    member: discord.Member,
    amount: int,
    score_type: Literal["message", "donation"] = "donation",
):
    user_id = str(member.id)
    ensure_member(member)

    if score_type == "message":
        leaderboard[user_id]["message_score"] = amount
        leaderboard[user_id]["rank_msg_progress"] = amount
        label = "message"
    else:
        leaderboard[user_id]["donation_score"] = amount
        leaderboard[user_id]["rank_don_progress"] = amount
        label = "donation"

    check_rank_up(user_id)
    save_leaderboard(interaction.guild.id)
    await update_roles(member, interaction.guild)

    msg = (
        f"Set {member.mention}'s {label} score to **{amount}**. "
        f"(Messages: **{leaderboard[user_id]['message_score']}** | Donations: **{leaderboard[user_id]['donation_score']}**)"
    )
    bot_channel = discord.utils.get(interaction.guild.text_channels, name="bot-logs")
    if bot_channel:
        await bot_channel.send(msg)

    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="remove_score", description="Remove points from a user's score")
@app_commands.describe(
    member="The member to remove points from",
    amount="Number of points to remove",
    score_type="Whether to remove message or donation points"
)
@app_commands.checks.has_any_role(*ADMIN_ROLES)
async def remove_score(
    interaction: discord.Interaction,
    member: discord.Member,
    amount: int,
    score_type: Literal["message", "donation"] = "donation",
):
    user_id = str(member.id)
    ensure_member(member)

    if score_type == "message":
        leaderboard[user_id]["message_score"] = max(0, leaderboard[user_id]["message_score"] - amount)
        leaderboard[user_id]["rank_msg_progress"] = max(0, leaderboard[user_id]["rank_msg_progress"] - amount)
        label = "message"
    else:
        leaderboard[user_id]["donation_score"] = max(0, leaderboard[user_id]["donation_score"] - amount)
        leaderboard[user_id]["rank_don_progress"] = max(0, leaderboard[user_id]["rank_don_progress"] - amount)
        label = "donation"

    save_leaderboard(interaction.guild.id)

    msg = (
        f"Removed **{amount}** {label} points from {member.mention}. "
        f"(Messages: **{leaderboard[user_id]['message_score']}** | Donations: **{leaderboard[user_id]['donation_score']}**)"
    )
    bot_channel = discord.utils.get(interaction.guild.text_channels, name="bot-logs")
    if bot_channel:
        await bot_channel.send(msg)

    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="get_score", description="Get a user's lifetime message and donation points")
@app_commands.describe(member="The member to check (defaults to you)")
async def get_score(interaction: discord.Interaction, member: Optional[discord.Member] = None):
    target = member or interaction.user
    user_id = str(target.id)

    if user_id not in leaderboard:
        await interaction.response.send_message(f"{target.mention} has no score yet.")
        return

    msg_score = leaderboard[user_id].get("message_score", 0)
    don_score = leaderboard[user_id].get("donation_score", 0)
    await interaction.response.send_message(
        f"{target.mention} — 💬 **{msg_score}** message points | 🎁 **{don_score}** donation points"
    )


@bot.tree.command(name="get_level", description="Get a user's current rank and progress to the next rank")
@app_commands.describe(member="The member to check (defaults to you)")
async def get_level(interaction: discord.Interaction, member: Optional[discord.Member] = None):
    target = member or interaction.user
    user_id = str(target.id)

    if user_id not in leaderboard:
        await interaction.response.send_message(f"{target.mention} has no score yet.")
        return

    data = leaderboard[user_id]
    msg_score = data.get("message_score", 0)
    don_score = data.get("donation_score", 0)
    rank_index = data.get("rank_index", 0)
    msg_progress = data.get("rank_msg_progress", 0)
    don_progress = data.get("rank_don_progress", 0)

    current_role = SORTED_ROLE_NAMES[rank_index - 1] if rank_index > 0 else None

    if rank_index >= len(SORTED_ROLE_NAMES):
        await interaction.response.send_message(
            f"{target.mention} is at the max level: 🏆 **{current_role}**!\n"
            f"💬 Lifetime message points: **{msg_score}** | 🎁 Lifetime donation points: **{don_score}**"
        )
        return

    next_role_name = SORTED_ROLE_NAMES[rank_index]
    next_msg_threshold, next_don_threshold = ROLE_THRESHOLDS[next_role_name]
    msg_needed = max(0, next_msg_threshold - msg_progress)
    don_needed = max(0, next_don_threshold - don_progress)

    if current_role is None:
        await interaction.response.send_message(
            f"{target.mention} is not yet ranked.\n"
            f"💬 **{msg_needed}** message points or 🎁 **{don_needed}** donation points needed to reach **{next_role_name}**!"
        )
    else:
        await interaction.response.send_message(
            f"{target.mention} — current level: ⭐ **{current_role}**\n"
            f"💬 Lifetime message points: **{msg_score}** | 🎁 Lifetime donation points: **{don_score}**\n"
            f"📈 **{msg_needed}** message points or **{don_needed}** donation points needed to reach **{next_role_name}**!"
        )


@bot.tree.command(name="show_leaderboard", description="Display the top 10 users on the leaderboard")
@app_commands.describe(leaderboard_type="Which leaderboard to show")
@app_commands.checks.has_any_role(*ADMIN_ROLES)
async def show_leaderboard(
    interaction: discord.Interaction,
    leaderboard_type: Literal["message", "donation", "combined"] = "combined",
):
    load_leaderboard(interaction.guild.id)

    if not leaderboard:
        await interaction.response.send_message("The leaderboard is empty!")
        return

    if leaderboard_type == "message":
        sorted_lb = sorted(leaderboard.items(), key=lambda x: x[1].get("message_score", 0), reverse=True)
        title = "**🏆 Message Leaderboard 🏆**\n"
    elif leaderboard_type == "donation":
        sorted_lb = sorted(leaderboard.items(), key=lambda x: x[1].get("donation_score", 0), reverse=True)
        title = "**🏆 Donation Leaderboard 🏆**\n"
    else:
        sorted_lb = sorted(
            leaderboard.items(),
            key=lambda x: x[1].get("message_score", 0) + 10 * x[1].get("donation_score", 0),
            reverse=True
        )
        title = "**🏆 Leaderboard 🏆**\n"

    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = [title]

    for rank, (user_id, data) in enumerate(sorted_lb[:10], start=1):
        member = interaction.guild.get_member(int(user_id))
        name = member.display_name if member else f"Unknown User ({user_id})"
        medal = medals.get(rank, f"`#{rank}`")
        msg_score = data.get("message_score", 0)
        don_score = data.get("donation_score", 0)
        lines.append(f"{medal} **{name}** — 💬 {msg_score} | 🎁 ${don_score}")

    await interaction.response.send_message("\n".join(lines))


# Global error handler for missing roles on slash commands
@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingAnyRole):
        await interaction.response.send_message(
            "❌ You need one of the admin roles to use this command.",
            ephemeral=True,
        )
    elif isinstance(error, app_commands.CheckFailure):
        await interaction.response.send_message(
            "❌ You don't have permission to use this command.",
            ephemeral=True,
        )
    else:
        print(f"Slash command error: {error}")
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "❌ Something went wrong running that command.",
                ephemeral=True,
            )


bot.run(token, log_handler=handler, log_level=logging.DEBUG)
