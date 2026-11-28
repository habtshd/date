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

# Official Telegram RestrictedEmoji custom_emoji_id mappings
CUSTOM_EMOJI_IDS: dict[str, str] = {
    "😍": "5372886001465170842",
    "🥰": "5370900820336319679",
    "😎": "5373141891321699086",
    "🤩": "5373026167722876724",
    "🥳": "5370870691140737817",
    "👍": "5469770542288478598",
    "👎": "5472309400536358507",
    "👋": "5472055112702629499",
    "👤": "5373012449597335010",
    "👑": "5467406098367521267",
    "🌟": "5458799228719472718",
    "✨": "5472164874886846699",
    "🔥": "5420315771991497307",
    "🥂": "5372923951796198347",
    "🏦": "5264895611517300926",
    "📱": "5407025283456835913",
    "💡": "5472146462362048818",
    "💰": "5375296873982604963",
    "🪪": "5422683699130933153",
    "💎": "5471952986970267163",
    "🎉": "5436040291507247633",
    "✏️": "5334673106202010226",
    "🔍": "5188217332748527444",
    "❤️": "5449505950283078474",
    "💖": "5465540480538254161",
    "💘": "5452140079495518256",
    "❌": "5465665476971471368",
    "✅": "5427009714745517609",
    "🔄": "5264727218734524899",
    "➕": "5226945370684140473",
    "🔔": "5242628160297641831",
    "💬": "5465300082628763143",
    "🇪🇹": "5269679685393989166",
    "🎯": "5350460637182993292",
}

# Telegram Message Effects
EFFECT_FIRE = "5104841245755180586"
EFFECT_HEART = "5159385139981059251"
EFFECT_CONFETTI = "5046509860389126442"
