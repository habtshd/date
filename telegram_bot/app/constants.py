"""Domain constants, Telegram custom emoji IDs, and message effect IDs."""

ETHIOPIAN_CITIES: list[str] = [
    "Addis Ababa",
    "Adama",
    "Bahir Dar",
    "Gondar",
    "Jimma",
    "Hawassa",
    "Harar",
    "Dire Dawa",
    "Tigray",
]

# 5 commands only — Profile, preferences and matches are flow steps, not commands.
BOT_COMMANDS: tuple[tuple[str, str], ...] = (
    ("start", "Start & choose language"),
    ("explore", "Browse profiles"),
    ("verify", "Verify with Fayda ID"),
    ("terms", "View Terms & Conditions"),
    ("help", "Help & instructions"),
)

BOT_COMMANDS_AM: tuple[tuple[str, str], ...] = (
    ("start", "ጀምር እና ቋንቋ ምረጥ"),
    ("explore", "አጋር ፈልግ"),
    ("verify", "በFayda መታወቂያ ያረጋግጡ"),
    ("terms", "ውሎች እና ሁኔታዎች"),
    ("help", "እገዛ እና መመሪያ"),
)

# User lifecycle states
STATE_NEW = "new"
STATE_VERIFIED = "verified"
STATE_PROFILE_COMPLETE = "profile_complete"

# Languages
LANGUAGES: dict[str, str] = {
    "en": "🇬🇧 English",
    "am": "🇪🇹 አማርኛ",
}

# Hard age rule
MIN_AGE = 18
MAX_AGE = 99

# Flow profile & preference options (matching demonstration spec)
FLOW_GENDERS: tuple[str, ...] = ("Male", "Female")

RELIGIONS: tuple[str, ...] = (
    "Orthodox",
    "Protestant",
    "Muslim",
    "Catholic",
    "None",
    "Other",
)

WORK_STATUS_STUDENT = "Student"
WORK_STATUS_NO_WORK = "No work"
WORK_STATUS_HAS_WORK = "Has work"

SALARY_PRESETS: tuple[tuple[str, int], ...] = (
    ("1,000+", 1000),
    ("5,000+", 5000),
    ("10,000+", 10000),
    ("25,000+", 25000),
    ("50,000+", 50000),
    ("100,000", 100000),
)

FLOW_CITIES: tuple[str, ...] = tuple(ETHIOPIAN_CITIES)

LOCATIONS: tuple[str, ...] = (
    *FLOW_CITIES,
    "All Ethiopia",
    "Not Ethiopia",
)

SKIN_TONES: tuple[str, ...] = (
    "Dark",
    "Light",
    "Intermediate",
    "White",
)

HEIGHT_PRESETS: tuple[float, ...] = (1.5, 1.6, 1.7, 1.8, 1.9, 2.0, 2.1)
MIN_HEIGHT_M = 1.0
MAX_HEIGHT_M = 2.5

BODY_TYPES: tuple[str, ...] = (
    "Skinny",
    "Average",
    "Fat",
)

FLOW_GOALS: tuple[str, ...] = (
    "Long term",
    "Friends",
    "Marriage",
    "Partner",
    "Available for all",
)

# Partner age range (older "Above my age" / "Under my age" choices still match).
PREF_AGE_OPTIONS: tuple[str, ...] = (
    "18-24",
    "25-30",
    "31-35",
    "36-45",
    "46+",
    "Any",
)

# Your own education, and the partner education you prefer.
EDUCATION_LEVELS: tuple[str, ...] = (
    "High school",
    "Diploma",
    "Degree",
    "Masters or higher",
)
PREF_EDUCATION_OPTIONS: tuple[str, ...] = EDUCATION_LEVELS

PREF_PHYSICAL_OPTIONS: tuple[str, ...] = (
    "Taller than me",
    "Shorter than me",
    "Dark",
    "Light",
    "Intermediate",
    "White",
    "Fat",
    "Skinny",
)

PREF_WORK_MONEY_OPTIONS: tuple[str, ...] = (
    "Has work",
    "No work",
    "Student",
    "Above my salary",
    "Below my salary",
)

PREF_LOCATION_OPTIONS: tuple[str, ...] = LOCATIONS
PREF_GOAL_OPTIONS: tuple[str, ...] = ("Marriage", "Dating", "Friendship")
PREF_RELIGION_OPTIONS: tuple[str, ...] = RELIGIONS
PREF_SENSITIVE_OPTIONS: tuple[str, ...] = (
    "Virgin",
    "Not virgin",
    "Divorced",
    "Have baby",
)

AGE_QUICK_CHOICES: tuple[int, ...] = (
    18, 19, 20, 21, 22, 23, 24, 25,
    26, 27, 28, 29, 30, 32, 35, 40,
)

TOP_LIMIT = 5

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

# The only accounts users may pay into. Receipts are checked against these.
CONNECTION_FEE_ETB = 150.0
OFFICIAL_PAYMENT_ACCOUNTS: tuple[dict[str, str], ...] = (
    {"id": "telebirr", "bank": "Telebirr", "accountNumber": "0901779055"},
    {"id": "cbe", "bank": "Commercial Bank of Ethiopia (CBE)", "accountNumber": "1000307547717"},
    {"id": "boa", "bank": "Bank of Abyssinia (BOA)", "accountNumber": "257237327"},
)
SUPPORT_CONTACTS: tuple[str, ...] = ("@habtemariamD", "@surafeldelelew")

# Wallet: in-app coins only (no cash-out). Sending interest costs coins; the 150 ETB
# connection unlock after acceptance is separate and unchanged.
INTEREST_COST_COINS = 10
GAME_DAILY_COIN_CAP = 10
TOPUP_PACKAGES: tuple[tuple[int, int], ...] = ((50, 100), (100, 220))  # (ETB, coins)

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
    # Aliases mapped to verified animated custom emoji IDs
    "🤝": "6021642336239360403",  # animated people/connections icon
    "🎮": "6025879072368761539",  # animated target/game icon
    "🪙": "5294399519989981899",  # animated coin/wallet icon
}

# Telegram Message Effects
EFFECT_FIRE = "5104841245755180586"
EFFECT_HEART = "5159385139981059251"
EFFECT_CONFETTI = "5046509860389126442"

# Amharic translations for flow button & option labels (callback_data stays invariant)
AM_LABELS: dict[str, str] = {
    # Cities / Locations
    "Addis Ababa": "አዲስ አበባ",
    "Adama": "አዳማ",
    "Bahir Dar": "ባህር ዳር",
    "Gondar": "ጎንደር",
    "Jimma": "ጅማ",
    "Hawassa": "ሀዋሳ",
    "Harar": "ሐረር",
    "Dire Dawa": "ድሬዳዋ",
    "Tigray": "ትግራይ",
    "All Ethiopia": "መላው ኢትዮጵያ",
    "Not Ethiopia": "ከኢትዮጵያ ውጭ",
    # Gender
    "Male": "ወንድ",
    "Female": "ሴት",
    "👨 Male": "👨 ወንድ",
    "👩 Female": "👩 ሴት",
    # Religion
    "Orthodox": "ኦርቶዶክስ",
    "Protestant": "ፕሮቴስታንት",
    "Muslim": "ሙስሊም",
    "Catholic": "ካቶሊክ",
    "None": "ምንም",
    "Other": "ሌላ",
    # Work & jobs
    "Student": "ተማሪ",
    "Has work": "ስራ አለኝ",
    "No work": "ስራ የለኝም",
    "🎓 Student": "🎓 ተማሪ",
    "💼 Has work (Job)": "💼 ስራ አለኝ",
    "🏠 No work": "🏠 ስራ የለኝም",
    "Engineer": "መሐንዲስ",
    "Teacher": "መምህር",
    "Doctor": "ዶክተር",
    "Business": "ነጋዴ",
    "Designer": "ዲዛይነር",
    "Developer": "ሶፍትዌር አበልጻጊ",
    # Skin
    "Dark": "ጠይም (ጥቁር)",
    "Light": "ቀይ",
    "Intermediate": "መካከለኛ",
    "White": "ነጭ",
    # Body
    "Skinny": "ቀጭን",
    "Average": "መካከለኛ",
    "Fat": "ወፍራም",
    # Goals
    "Long term": "የረጅም ጊዜ ግንኙነት",
    "Friends": "ጓደኝነት",
    "Marriage": "ጋብቻ",
    "Partner": "አጋር",
    "Available for all": "ለሁሉም ዝግጁ",
    # Match preferences
    "Above my age": "ከዕድሜዬ በላይ",
    "Under my age": "ከዕድሜዬ በታች",
    "Any": "ማንኛውም",
    "Taller than me": "ከኔ የሚረዝም",
    "Shorter than me": "ከኔ የሚያጥር",
    "Above my salary": "ከደመወዜ በላይ",
    "Below my salary": "ከደመወዜ በታች",
    "Virgin": "ድንግል",
    "Not virgin": "ድንግል ያልሆነ/ች",
    "Divorced": "የተፋታ/ች",
    "Have baby": "ልጅ ያለው/ላት",
    # Navigation & action buttons
    "Verify with Fayda": "በFayda ያረጋግጡ",
    "Continue Unverified": "ያለ ማረጋገጫ ቀጥል",
    "Back to Explore": "ወደ አጋር ፈልግ ተመለስ",
    "Matches (Top 5)": "የተመረጡ",
    "Connections": "ግንኙነቶቼ",
    "Explore": "አጋር ፈልግ",
    "Home": "ዋና ማውጫ",
    "Send Interest": "ፍላጎት ይላኩ",
    "Interest Sent 💖": "ፍላጎት ተልኳል 💖",
    "View Profile": "መገለጫ ይመልከቱ",
    "Accept": "ተቀበል",
    "Decline": "አትቀበል",
    "Block": "አግድ",
    "Continue to Payment": "ወደ ክፍያ ይቀጥሉ",
    "Verified": "ተረጋግጧል",
    "Verify Now": "አሁን ያረጋግጡ",
    "Edit Profile": "አካውንት ያስተካክሉ",
    "Help": "እገዛ",
    "Terms": "ውሎች",
    "Language": "ቋንቋ",
    "Delete Account": "አካውንት ሰርዝ",
    "Notifications": "ማሳወቂያዎች",
    "Posts & Ideas": "ልጥፎችና ሀሳቦች",
    "Dating Games": "የፍቅር ጨዋታዎች",
    "Settings": "ቅንብሮች",
    "Wallet": "ቦርሳ",
    "Skip": "ዝለል",
    "Skip ⏭": "ዝለል ⏭",
    "Dating": "የፍቅር ጓደኝነት",
    "Friendship": "ጓደኝነት",
    "High school": "ሁለተኛ ደረጃ",
    "Diploma": "ዲፕሎማ",
    "Degree": "ዲግሪ",
    "Masters or higher": "ማስተርስ እና ከዚያ በላይ",
    "Photo": "ፎቶ",
    "Bio": "መግለጫ",
    "Age": "ዕድሜ",
    "City": "ከተማ",
    "Education": "ትምህርት",
    "Preferences": "የአጋር ምርጫዎች",
    "Age range": "የዕድሜ ክልል",
    "Location": "አካባቢ",
    "Religion": "ሃይማኖት",
    "Relationship goal": "የግንኙነት ዓላማ",
    "Physical": "አካላዊ ሁኔታ",
    "Work & money": "ስራ እና ገቢ",
    "Background": "የአጋር ሁኔታ",
    "Back": "ተመለስ",
    "Privacy & Safety": "ግላዊነትና ደህንነት",
    "Yes, Delete My Account": "አዎ፣ አካውንቴን ሰርዝ",
    "Cancel": "ሰርዝ",
    "Start Fresh": "ከአዲስ ጀምር",
    "⬅️ Prev": "⬅️ ቀዳሚ",
    "Next ➡️": "ቀጣይ ➡️",
    "Done ✅": "ተጠናቋል ✅",
    "Custom Amount": "ሌላ መጠን ያስገቡ",
    "Custom Height": "ሌላ ቁመት ያስገቡ",
    "Custom Work": "ሌላ ስራ ያስገቡ",
    "Custom Job": "ሌላ የስራ ስም ያስገቡ",
    "Keep Current Photo ➡️": "ያለውን ፎቶ ይያዙ ➡️",
    "Keep Current & Next ➡️": "ያለውን ይያዙ እና ቀጥል ➡️",
    "🌐 Public (Visible)": "🌐 ይፋዊ (Public)",
    "🔒 Private (Spoiler Locked)": "🔒 ግላዊ (በSpoiler የተቆለፈ)",
    "Request Photo Permission": "የፎቶ ፈቃድ ይጠይቁ",
    "Allow Photo": "ፎቶ ፍቀድ",
    "Decline Photo": "ፎቶ አትፍቀድ",
    "Agree & Continue": "እስማማለሁ እና ቀጥል",
    "Disagree (Home)": "አልስማማም (ዋና ማውጫ)",
}


def tr_label(text: str, lang: str = "en") -> str:
    """Return Amharic display label when lang == 'am', falling back to English."""
    if lang == "am":
        return AM_LABELS.get(text, text)
    return text
