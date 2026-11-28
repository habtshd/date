const fs = require('fs');
const path = require('path');

const femaleNames = [
  'Bethlehem', 'Selamawit', 'Liya', 'Meron', 'Rahel', 'Hana', 'Tsion', 'Saron',
  'Hermela', 'Meklit', 'Frehiwot', 'Mahlet', 'Eyerusalem', 'Martha', 'Gelila', 'Feven',
  'Senait', 'Rediet', 'Samrawit', 'Ruth', 'Hawi', 'Semhar', 'Blen', 'Sosina',
  'Aster', 'Tigist', 'Saba', 'Tinsae', 'Bethel', 'Kalkidan', 'Fasika', 'Melat',
  'Biruktawit', 'Eden', 'Helina', 'Hilina', 'Jerusalem', 'Kidist', 'Lensa', 'Lewam',
  'Lulit', 'Makeda', 'Meseret', 'Mihret', 'Nardos', 'Rekik', 'Robsan', 'Sitra',
  'Yordanos', 'Dagmawit'
];

const maleNames = [
  'Dawit', 'Yohannes', 'Abel', 'Natnael', 'Kirubel', 'Yared', 'Eyob', 'Michael',
  'Samson', 'Nahom', 'Robel', 'Fikru', 'Biruk', 'Biniyam', 'Tamirat', 'Haile',
  'Tewodros', 'Samuel', 'Daniel', 'Fitsum', 'Mulugeta', 'Elias', 'Girma', 'Negash',
  'Eskinder', 'Kaleab', 'Desta', 'Worku', 'Alazar', 'Yonatan', 'Aman', 'Bereket',
  'Dagim', 'Henok', 'Leul', 'Mikiyas', 'Nebiyu', 'Surafel', 'Tedros', 'Temesgen',
  'Tesfaye', 'Tomas', 'Yonas', 'Yosef', 'Zerihun', 'Anteneh', 'Ashenafi', 'Ermias',
  'Habtamu', 'Kassahun'
];

const cities = [
  'Bole, Addis Ababa',
  'Sarbet, Addis Ababa',
  'Kazanchis, Addis Ababa',
  'CMC, Addis Ababa',
  'Piassa, Addis Ababa',
  'Old Airport, Addis Ababa',
  'Summit, Addis Ababa',
  'Gerji, Addis Ababa',
  'Hawassa',
  'Bahir Dar',
  'Bishoftu',
  'Dire Dawa',
  'Adama',
  'Gondar'
];

const relationshipGoals = [
  'MARRIAGE',
  'SERIOUS_RELATIONSHIP',
  'DATING',
  'FRIENDSHIP'
];

const interestsPool = [
  'Coffee Ceremony', 'Ethiopian Literature', 'Traditional Music', 'Tech & Startups',
  'Hiking & Entoto', 'Architecture', 'Cooking & Food', 'Running & Athletics',
  'Photography', 'Jazz & Soul', 'Travel & Roadtrips', 'Art & Design',
  'Faith & Spirituality', 'Family Gatherings', 'Cinema & Film', 'Volunteering',
  'Fitness & Gym', 'Fashion & Habesha Kemis', 'Bilingual Poetry', 'Entrepreneurship',
  'Nature & Camping', 'Cultural Heritage', 'Board Games', 'History & Philosophy'
];

const femalePortraits = [
  'https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1517841905240-472988babdf9?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1531746020798-e6953c6e8e04?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1524504388940-b1c1722653e1?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1544005313-94ddf0286df2?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1494790108377-be9c29b29330?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1529626455594-4ff0802cfb7e?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1508214751196-bcfd4ca60f91?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1521119989659-a83eee488004?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1548142813-c348350df52b?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1531123897727-8f129e1688ce?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1573496359142-b8d87734a5a2?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1567532939604-b6b5b0db2604?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1589156280159-27698a70f29e?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1580489944761-15a19d654956?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1502823403499-6ccfcf4fb453?auto=format&fit=crop&w=800&q=80'
];

const malePortraits = [
  'https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1500648767791-00dcc994a43e?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1492562080023-ab3db95bfbce?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1506794778202-cad84cf45f1d?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1519085360753-af0119f7cbe7?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1522075469751-3a6694fb2f61?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1539571696357-5a69c17a67c6?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1513956589380-bad6acb9b9d4?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1501196354995-cbb51c65aaea?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1508214751196-bcfd4ca60f91?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1463453091185-61582044d556?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1500648767791-00dcc994a43e?auto=format&fit=crop&w=800&q=80',
  'https://images.unsplash.com/photo-1506794778202-cad84cf45f1d?auto=format&fit=crop&w=800&q=80'
];

const femaleBios = [
  'Architectural heritage designer passionate about preserving historic Addis while embracing modern eco-design. Sunday morning Buna ceremonies are sacred to me.',
  'Software engineer and avid book lover. You will usually find me sipping spiced tea at Fendika or hiking through Entoto forest.',
  'Medical doctor with a heart for community health. Believer in kindness, deep conversations, and spontaneous weekend road trips to Bishoftu.',
  'Creative director working with Habesha fashion and textile artisans. Looking for an emotionally mature partner who values family roots.',
  'Fintech product lead who loves jazz, Ethiopian philosophy, and trying out every rooftop cafe across Bole and Kazanchis.',
  'Civil aviation engineer. When not working with airplanes, I love classical acoustic music, cooking traditional Doro Wat, and Sunday church.',
  'University lecturer in economics. Big fan of intellectual debates, Baalu Girma novels, and tranquil evening walks.',
  'Urban planner passionate about making our Ethiopian cities greener. Looking for someone grounded, ambitious, and family-oriented.',
  'Specialty coffee roaster exploring Yirgacheffe and Sidama micro-lots. Let’s share stories over the purest freshly brewed buna.',
  'Humanitarian specialist traveling across East Africa. Appreciates emotional honesty, cultural pride, and peaceful weekend getaways.'
];

const maleBios = [
  'Fintech founder building digital payment systems. Passionate about Ethiopian literature, Sunday morning runs in Jan Meda, and jazz.',
  'Architect building sustainable spaces in Addis Ababa. Love sketching old Piassa architecture, Entoto hikes, and traditional buna.',
  'Cardiology resident dedicated to healthcare access. Believes in mutual respect, laughter, and building a meaningful family together.',
  'Data scientist and photographer capturing the vibrant energy of Addis Ababa. Looking for someone who shares curiosity and warmth.',
  'Civil engineer managing infrastructure projects across Ethiopia. Enjoys road trips to Lake Wonchi, traditional music, and quiet evenings.',
  'Creative writer and digital marketer. Passionate about Ethiopian poetry, theater at National Theatre, and deep late-night chats.',
  'Solar energy entrepreneur bringing clean power to rural communities. Grounded in faith, values, and continuous growth.',
  'Graphic designer and contemporary painter. Looking for a partner who appreciates art, good food, and genuine authenticity.',
  'Commercial pilot based in Addis Ababa. When grounded, I enjoy cozy family gatherings, cycling, and reading history.',
  'Cybersecurity consultant who balances tech life with traditional acoustic music and volunteering at youth community centers.'
];

// Generate 100 Profiles
const profiles = [];
for (let i = 1; i <= 100; i++) {
  const isFemale = i % 2 === 1;
  const nameList = isFemale ? femaleNames : maleNames;
  const portraitList = isFemale ? femalePortraits : malePortraits;
  const bioList = isFemale ? femaleBios : maleBios;

  const firstName = nameList[(i - 1) % nameList.length];
  const age = 22 + ((i * 7) % 14); // 22 to 35
  const birthYear = 2026 - age;
  const birthMonth = String(1 + ((i * 3) % 12)).padStart(2, '0');
  const birthDay = String(1 + ((i * 5) % 28)).padStart(2, '0');
  const city = cities[(i - 1) % cities.length];
  const goal = relationshipGoals[(i - 1) % relationshipGoals.length];
  const bio = bioList[(i - 1) % bioList.length];

  const primaryPhoto = portraitList[(i - 1) % portraitList.length];
  const secondaryPhoto = portraitList[(i + 3) % portraitList.length];

  // Pick 3-4 interests
  const interests = [
    interestsPool[(i * 2) % interestsPool.length],
    interestsPool[(i * 3 + 1) % interestsPool.length],
    interestsPool[(i * 5 + 2) % interestsPool.length],
    interestsPool[(i * 7 + 3) % interestsPool.length],
  ].filter((v, idx, arr) => arr.indexOf(v) === idx);

  profiles.push({
    userId: `usr-feed-${i}`,
    firstName,
    dateOfBirth: `${birthYear}-${birthMonth}-${birthDay}`,
    age,
    gender: isFemale ? 'FEMALE' : 'MALE',
    city,
    relationshipGoal: goal,
    bio,
    interests,
    photos: [
      {
        id: `p-${i}-1`,
        url: primaryPhoto,
        isPrimary: true,
        order: 0,
      },
      {
        id: `p-${i}-2`,
        url: secondaryPhoto,
        isPrimary: false,
        order: 1,
      },
    ],
    isVerified: true,
    faydaVerified: true,
    faydaIdNumber: `FAN-${1000 + i}-ET`,
  });
}

// Generate 100 Posts
const postCategories = ['Date Idea', 'Deep Thought', 'Coffee & Culture', 'Weekend Plan', 'Question'];
const postImagePool = [
  'https://images.unsplash.com/photo-1514432324607-a09d9b4aefdd?auto=format&fit=crop&w=1000&q=80',
  'https://images.unsplash.com/photo-1469854523086-cc02fe5d8800?auto=format&fit=crop&w=1000&q=80',
  'https://images.unsplash.com/photo-1511192336575-5a79af67a629?auto=format&fit=crop&w=1000&q=80',
  'https://images.unsplash.com/photo-1501339847302-ac426a4a7cbb?auto=format&fit=crop&w=1000&q=80',
  'https://images.unsplash.com/photo-1442512595331-e89e73853f31?auto=format&fit=crop&w=1000&q=80',
  'https://images.unsplash.com/photo-1497935586351-b67a49e012bf?auto=format&fit=crop&w=1000&q=80',
  'https://images.unsplash.com/photo-1517248135467-4c7edcad34c4?auto=format&fit=crop&w=1000&q=80',
  'https://images.unsplash.com/photo-1470225620780-dba8ba36b745?auto=format&fit=crop&w=1000&q=80',
  'https://images.unsplash.com/photo-1528605248644-14dd04022da1?auto=format&fit=crop&w=1000&q=80',
  'https://images.unsplash.com/photo-1447752875215-b2761acb3c5d?auto=format&fit=crop&w=1000&q=80',
];

const postContentTemplates = [
  {
    cat: 'Date Idea',
    text: 'A traditional Buna Qala coffee ceremony with freshly popped corn, followed by an afternoon stroll along Entoto Park overlooking the Addis skyline. ☕🌿',
  },
  {
    cat: 'Deep Thought',
    text: 'A healthy partnership does not ask you to sacrifice your Ethiopian cultural heritage for modern ambitions; it blends both gracefully into something beautiful. ✨',
  },
  {
    cat: 'Weekend Plan',
    text: 'Heading down to Bishoftu for lakeside acoustic jazz, reading contemporary poetry, and recharging away from city traffic. Who loves spontaneous road trips? 🚗🌊',
  },
  {
    cat: 'Coffee & Culture',
    text: 'Nothing connects two souls faster than sitting together during the three traditional rounds of Buna: Abol, Tona, and Bereka. It teaches patience and presence. ☕🕯️',
  },
  {
    cat: 'Question',
    text: 'What is your favorite quiet cafe in Addis Ababa for an intimate, meaningful conversation? Looking for recommendations! ☕📖',
  },
  {
    cat: 'Date Idea',
    text: 'Visiting the contemporary art gallery at Alliance Française in Piassa, then stopping for macchiato and pastry at an old Italian-style bakery. 🎨☕',
  },
  {
    cat: 'Deep Thought',
    text: 'Finding your person in Ethiopia today means finding someone who respects your family and faith, but also empowers you to build your own dreams fearlessly. 🌟',
  },
  {
    cat: 'Weekend Plan',
    text: 'Saturday morning farmer market run, followed by cooking home-style Shiro Tegabino with fresh rosemary and injera with good friends. Simple joys! 🍲🥖',
  },
  {
    cat: 'Coffee & Culture',
    text: 'The scent of burning frankincense (Itan) mixed with freshly roasted coffee beans is the ultimate comforting sensory memory of home. 🇪🇹🕊️',
  },
  {
    cat: 'Question',
    text: 'If we could plan an ideal weekend getaway anywhere in Ethiopia, would you choose Lake Wonchi, Simien Mountains, or Lake Langano? 🏞️✨',
  },
  {
    cat: 'Date Idea',
    text: 'Sunset view from Mount Entoto observatory with warm tej or hot tea, discussing our favorite Ethiopian novels and childhood memories. 🌅📖',
  },
  {
    cat: 'Deep Thought',
    text: 'Real maturity is realizing that compatibility is not just shared hobbies, but shared values on loyalty, kindness, and how you treat people. 💫',
  },
  {
    cat: 'Weekend Plan',
    text: 'Camping by Lake Wonchi crater lake: clean mountain air, horseback trails, and campfire conversations under starry skies. 🏕️🐴✨',
  },
  {
    cat: 'Coffee & Culture',
    text: 'Did you know Ethiopian coffee ceremony dates back centuries as our first social network? Gathering, sharing community news, and blessing each other. ☕🤎',
  },
  {
    cat: 'Question',
    text: 'What book or Ethiopian novel shaped your perspective on relationships and life the most? 📚💭',
  },
];

const posts = [];
const now = Date.now();

for (let i = 1; i <= 100; i++) {
  const profileIndex = (i - 1) % profiles.length;
  const author = profiles[profileIndex];
  const template = postContentTemplates[(i - 1) % postContentTemplates.length];
  const hasImage = i % 3 !== 0; // 2 out of 3 have photos
  const imgUrl = hasImage ? postImagePool[(i - 1) % postImagePool.length] : null;

  // Distribute timestamps over past 5 days
  const timeOffsetMs = (i * 3600000 * 1.2); 
  const createdAt = new Date(now - timeOffsetMs).toISOString();

  posts.push({
    id: `post-${i}`,
    authorId: author.userId,
    authorName: author.firstName,
    authorAge: author.age,
    authorCity: author.city.split(',')[0].trim(),
    authorPhotoUrl: author.photos[0]?.url || '',
    category: template.cat,
    content: `${template.text} #${template.cat.replace(/\\s+/g, '')} #AddisDating`,
    imageUrl: imgUrl,
    likesCount: 5 + ((i * 13) % 95),
    isLiked: i % 7 === 0,
    createdAt,
  });
}

// Write mock-feed.js
const feedCode = `// 100 Verified Discovery Profiles (Ethiopian Mock Data)
const sampleProfiles = ${JSON.stringify(profiles, null, 2)};

module.exports = { sampleProfiles };
`;

// Write mock-posts.js
const postsCode = `// 100 Community Ideas & Thoughts Posts (Ethiopian Mock Data)
const initialPosts = ${JSON.stringify(posts, null, 2)};

module.exports = { initialPosts };
`;

fs.mkdirSync(path.join(__dirname, 'data'), { recursive: true });
fs.writeFileSync(path.join(__dirname, 'data', 'mock-feed.js'), feedCode, 'utf8');
fs.writeFileSync(path.join(__dirname, 'data', 'mock-posts.js'), postsCode, 'utf8');

console.log(`Successfully generated:`);
console.log(`- ${profiles.length} discovery feed profiles in backend/data/mock-feed.js`);
console.log(`- ${posts.length} community posts in backend/data/mock-posts.js`);
