"""Domain constants matching the backend API and original Flutter client."""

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
    "CHAPA": "Chapa (Telebirr / Cards / Mobile)",
    "TELEBIRR": "Telebirr Instant",
    "CBE_BIRR": "CBE Birr",
    "MANUAL": "Manual Bank Transfer",
}

# Main reply keyboard labels
MENU_DISCOVER = "🔍 Discover"
MENU_POSTS = "💡 Posts"
MENU_MATCHES = "💖 Matches"
MENU_CHATS = "💬 Chats"
MENU_PROFILE = "👤 Profile"
MENU_ALERTS = "🔔 Alerts"
MENU_SETTINGS = "⚙️ Settings"
MENU_VERIFY = "🪪 Verify ID"
