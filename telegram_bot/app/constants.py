"""Domain constants, Telegram custom emoji IDs, and message effect IDs."""

ETHIOPIAN_CITIES: list[str] = [
    "Addis Ababa",
    "Hawassa",
    "Bahir Dar",
    "Dire Dawa",
    "Gondar",
    "Mekelle",
    "Adama",
    "Bishoftu",
    "Jimma",
]

GENDERS: dict[str, str] = {
    "FEMALE": "Female",
    "MALE": "Male",
    "OTHER": "Other",
}

PREFERRED_GENDERS: dict[str, str] = {
    "FEMALE": "Women",
    "MALE": "Men",
    "ANY": "Everyone",
}

RELATIONSHIP_GOALS: dict[str, str] = {
    "MARRIAGE": "Marriage / Long-term",
    "SERIOUS_RELATIONSHIP": "Serious Relationship",
    "DATING": "Dating",
    "GETTING_TO_KNOW": "Getting to Know Someone",
    "FRIENDSHIP": "Friendship",
}

DEFAULT_INTERESTS: list[dict[str, str]] = [
    {"id": "1", "name": "☕ Coffee Ceremony", "category": "Culture"},
    {"id": "2", "name": "🏔️ Simien Mountains", "category": "Travel"},
    {"id": "3", "name": "🎵 Ethio-Jazz & Music", "category": "Art"},
    {"id": "4", "name": "💻 Tech & Startups", "category": "Professional"},
    {"id": "5", "name": "📚 Ethiopian History", "category": "Education"},
    {"id": "6", "name": "🍲 Traditional Cooking", "category": "Lifestyle"},
    {"id": "7", "name": "🏃 Athletics & Running", "category": "Fitness"},
    {"id": "8", "name": "🎨 Visual Art & Heritage", "category": "Culture"},
    {"id": "9", "name": "✈️ World Travel", "category": "Lifestyle"},
    {"id": "10", "name": "📖 Literature & Poetry", "category": "Education"},
    {"id": "11", "name": "⚽ Football", "category": "Sports"},
    {"id": "12", "name": "🌱 Social Impact", "category": "Community"},
]

POST_CATEGORIES: list[str] = [
    "Date Idea",
    "Deep Thought",
    "Coffee & Culture",
    "Weekend Plan",
    "Question",
]

POST_CATEGORY_ICONS: dict[str, str] = {
    "Date Idea": "💡",
    "Deep Thought": "💭",
    "Coffee & Culture": "☕",
    "Weekend Plan": "🎯",
    "Question": "✨",
}

PHOTO_PRESETS: list[dict[str, str]] = [
    {
        "id": "buna",
        "label": "☕ Buna Ceremony",
        "url": "https://images.unsplash.com/photo-1514432324607-a09d9b4aefdd?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "id": "entoto",
        "label": "🌅 Entoto Sunrise",
        "url": "https://images.unsplash.com/photo-1506744038136-46273834b3fb?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "id": "bishoftu",
        "label": "🌊 Lake Bishoftu",
        "url": "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "id": "fendika",
        "label": "🎷 Fendika Jazz",
        "url": "https://images.unsplash.com/photo-1511192336575-5a79af67a629?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "id": "addis",
        "label": "🏙️ Addis Skyline",
        "url": "https://images.unsplash.com/photo-1477959858617-67f30bc75b82?auto=format&fit=crop&w=1000&q=80",
    },
]

REPORT_REASONS: dict[str, str] = {
    "HARASSMENT": "Harassment or Offensive Behavior",
    "INAPPROPRIATE_CONTENT": "Inappropriate Photos or Content",
    "SPAM": "Spam, Commercial, or Bot Activity",
    "FAKE_ACCOUNT": "Impersonation or Fake Account",
    "UNDERAGE": "Suspected Underage Account",
    "OTHER": "Other Safety Concern",
}

PAYMENT_PROVIDERS: dict[str, str] = {
    "CHAPA": "Chapa (Telebirr / Cards)",
    "TELEBIRR": "Telebirr Instant",
    "CBE_BIRR": "CBE Birr",
    "MANUAL": "Manual Bank Transfer",
}

# Hybrid high-end Telegram Premium custom emojis:
# - PremiumBadges (animated verified checkmarks)
# - Animated RestrictedEmoji (vibrant animated celebration/heart/crown/sparkle emojis)
# - SFSymbols (animated adaptive UI icons, needs_repainting=True)
CUSTOM_EMOJI_IDS: dict[str, str] = {
    # Verified Badges (PremiumBadges — animated)
    "✅": "5411309092427834175",
    "☑️": "5361891404878479492",
    "✔️": "5411592839442243387",
    # Vibrant Animated Premium Emojis (RestrictedEmoji — animated)
    "👑": "5467406098367521267",
    "🔥": "5420315771991497307",
    "💖": "5465540480538254161",
    "❤️": "5449505950283078474",
    "💘": "5452140079495518256",
    "🎉": "5436040291507247633",
    "✨": "5472164874886846699",
    "🌟": "5458799228719472718",
    "💎": "5471952986970267163",
    "🇪🇹": "5269679685393989166",
    # Adaptive Animated UI Icons (SFSymbols + TablerIcons + GlassIcons)
    "🔍": "6021451978993834164",
    "🔎": "6021451978993834164",
    "💡": "6019364380074843443",
    "➕": "6021659039367173797",
    "💬": "6019107055699236857",
    "👤": "6021437281615748449",
    "👥": "6021642336239360403",
    "🔔": "6021536113108196448",
    "📷": "6021321527952153006",
    "📸": "6021321527952153006",
    "🖼": "6021686501388064714",
    "🖼️": "6021686501388064714",
    "⚙️": "6021637109264160908",
    "⚙": "6021637109264160908",
    "🪪": "6021367625836140615",
    "🛡": "6019328362479097179",
    "🛡️": "6019328362479097179",
    "🔒": "6030789912205204974",
    "🔓": "6039401794080087203",
    "🏠": "6023896773162967617",
    "⭐️": "6024111667556653374",
    "⭐": "6024111667556653374",
    "🎯": "6025879072368761539",
    "💳": "6030602393933060595",
    "💰": "5294399519989981899",
    "🏦": "5300937164589124530",
    "📱": "6021839011381778328",
    "📍": "6023989024765516223",
    "✏️": "6030591832608479858",
    "🔄": "6030517456659814017",
    "❌": "5807651380332076999",
    "👎": "6021852682262682598",
    "👍": "6023940002008799618",
    "👋": "6023985511482268644",
    "👀": "6021517988346206310",
    "📖": "6021526054294788288",
    "❓": "5807800879553715710",
    "🌐": "6019205852831947754",
}

# Telegram Message Effects
EFFECT_FIRE = "5104841245755180586"
EFFECT_HEART = "5159385139981059251"
EFFECT_CONFETTI = "5046509860389126442"
