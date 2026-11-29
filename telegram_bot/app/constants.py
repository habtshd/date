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

# High-end adaptive UI icon set (Apple SFSymbols + TablerIcons + GlassIcons, needs_repainting=True)
CUSTOM_EMOJI_IDS: dict[str, str] = {
    "🔍": "6021451978993834164",  # SFSymbols magnifying glass
    "🔎": "6021451978993834164",  # SFSymbols magnifying glass
    "💡": "6019364380074843443",  # SFSymbols lightbulb
    "➕": "6021659039367173797",  # SFSymbols plus
    "💖": "6024112397701093503",  # SFSymbols heart
    "❤️": "6024112397701093503",  # SFSymbols heart
    "💘": "6024112397701093503",  # SFSymbols heart
    "💬": "6019107055699236857",  # SFSymbols chat bubble
    "👤": "6021437281615748449",  # SFSymbols person
    "👥": "6021642336239360403",  # SFSymbols people
    "🔔": "6021536113108196448",  # SFSymbols bell
    "📷": "6021321527952153006",  # SFSymbols camera
    "📸": "6021321527952153006",  # SFSymbols camera
    "🖼": "6021686501388064714",  # SFSymbols photo stack
    "🖼️": "6021686501388064714",  # SFSymbols photo stack
    "⚙️": "6021637109264160908",  # SFSymbols gear
    "⚙": "6021637109264160908",   # SFSymbols gear
    "✨": "6019145074749740966",  # SFSymbols sparkles
    "🪪": "6021367625836140615",  # SFSymbols ID card
    "🛡": "6019328362479097179",  # SFSymbols shield
    "🛡️": "6019328362479097179",  # SFSymbols shield
    "🔒": "6030789912205204974",  # SFSymbols lock
    "🔓": "6039401794080087203",  # GlassIcons unlock
    "🏠": "6023896773162967617",  # SFSymbols home
    "🌟": "6024111667556653374",  # SFSymbols star
    "⭐️": "6024111667556653374",  # SFSymbols star
    "⭐": "6024111667556653374",  # SFSymbols star
    "🎯": "6025879072368761539",  # SFSymbols target
    "💳": "6030602393933060595",  # SFSymbols card
    "💰": "5294399519989981899",  # TablerIcons money/pay
    "🏦": "5300937164589124530",  # IconsEmoji bank
    "📱": "6021839011381778328",  # SFSymbols phone
    "📍": "6023989024765516223",  # SFSymbols pin
    "✏️": "6030591832608479858",  # SFSymbols pencil
    "🔄": "6030517456659814017",  # SFSymbols refresh
    "❌": "5807651380332076999",  # SFSymbols xmark
    "✅": "6019175208240289774",  # SFSymbols checkmark
    "👎": "6021852682262682598",  # SFSymbols thumbs down
    "👍": "6023940002008799618",  # SFSymbols thumbs up
    "🔥": "6021384767050618542",  # SFSymbols flame
    "🎉": "6023579259115674297",  # SFSymbols celebration
    "👋": "6023985511482268644",  # SFSymbols wave
    "👑": "6021428854889913572",  # SFSymbols crown
    "👀": "6021517988346206310",  # SFSymbols eye
    "📖": "6021526054294788288",  # SFSymbols book
    "❓": "5807800879553715710",  # SFSymbols question mark
    "🌐": "6019205852831947754",  # SFSymbols globe
    "🇪🇹": "5269679685393989166",  # Ethiopian flag
}

# Telegram Message Effects
EFFECT_FIRE = "5104841245755180586"
EFFECT_HEART = "5159385139981059251"
EFFECT_CONFETTI = "5046509860389126442"
