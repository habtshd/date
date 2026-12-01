import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();

async function main() {
  console.log('🌱 Seeding database according to Phase 2 specification...');

  // 1. Seed Interests
  const interestNames = [
    'Music',
    'Football',
    'Travel',
    'Reading',
    'Fitness',
    'Cooking',
    'Movies',
    'Business',
    'Technology',
    'Art',
    'Bunna & Coffee',
    'Ethio-Jazz',
  ];

  for (const name of interestNames) {
    await prisma.interest.upsert({
      where: { name },
      create: { name },
      update: {},
    });
  }
  console.log(`✅ Seeded ${interestNames.length} interests`);
  console.log('🎉 Seeding completed successfully!');
}

main()
  .catch((e) => {
    console.error('Seeding failed:', e);
    process.exit(1);
  })
  .finally(async () => {
    await prisma.$disconnect();
  });
