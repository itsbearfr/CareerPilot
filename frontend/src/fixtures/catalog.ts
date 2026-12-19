import type { Activity, WorkspaceData, Opportunity } from '@/types/demo'

// A fixed fictional Monday keeps the cards, timeline and assistant on one clock.
const employers = [
  'Orbit Labs',
  'Vertex',
  'Forma',
  'Northstar',
  'Luma Systems',
  'Cobalt',
  'Fieldwork',
  'Pollen',
  'Quanta Forge',
  'Cloudline',
]
const locations = [
  'Bengaluru',
  'Hyderabad',
  'Pune',
  'Chennai',
  'Mumbai',
  'Gurugram',
  'Delhi',
  'Kochi',
  'Noida',
  'Ahmedabad',
]
const tracks = [
  [
    'Machine Learning Intern',
    ['Python', 'PyTorch', 'NLP'],
    'Explore language models and compare retrieval results on a sample dataset.',
  ],
  [
    'Backend Engineering Intern',
    ['Python', 'FastAPI', 'PostgreSQL'],
    'Design a small API and improve database queries for an analytics product.',
  ],
  [
    'Full Stack Intern',
    ['TypeScript', 'Vue', 'Node.js'],
    'Build accessible search components and connect them to a typed API.',
  ],
  [
    'AI Research Intern',
    ['Python', 'NLP', 'Transformers'],
    'Test retrieval methods and explain errors in a research notebook.',
  ],
  [
    'Data Science Intern',
    ['SQL', 'Pandas', 'Python'],
    'Analyze product usage patterns and validate a simple forecast.',
  ],
  [
    'Product Design Intern',
    ['Figma', 'UX research', 'Prototyping'],
    'Prototype accessible onboarding flows and study usability feedback.',
  ],
  [
    'Software Engineering Intern',
    ['Java', 'Git', 'SQL'],
    'Add automated tests and a reporting feature to a small developer tool.',
  ],
  [
    'Data Engineering Intern',
    ['Python', 'Spark', 'SQL'],
    'Build a repeatable ingestion pipeline and check data quality.',
  ],
  [
    'Frontend Intern',
    ['React', 'TypeScript', 'CSS'],
    'Develop responsive interface components and test keyboard access.',
  ],
  [
    'Cloud Engineering Intern',
    ['Docker', 'Go', 'Linux'],
    'Design health checks for a sandbox deployment.',
  ],
] as const
const modes = ['Remote', 'Hybrid', 'On-site'] as const

function role(i: number): Opportunity {
  const companyIndex = i % 10
  const trackIndex = (companyIndex + Math.floor(i / 10)) % 10
  const [title, skills, summary] = tracks[trackIndex]!
  const mark = companyIndex % 6
  const mode = modes[i % 3]!
  const city = locations[(i + Math.floor(i / 100)) % 10]!
  const deadline =
    i === 0
      ? 'Jun 12'
      : i === 1
        ? 'Jun 15'
        : i === 2
          ? 'Jun 18'
          : i === 3 || i === 4
            ? 'Today'
            : i === 7
              ? 'Tomorrow'
              : 'Jun ' + (10 + ((i * 7) % 20))
  return {
    id: 'demo-' + i,
    company: employers[companyIndex]!,
    title,
    mark,
    location:
      mode === 'Remote'
        ? ['India', 'Asia', 'Europe', 'Americas', 'Global team'][Math.floor(i / 100)]!
        : city,
    mode,
    skills: [...skills],
    match: [96, 94, 91, 90, 89, 88][i] ?? Math.max(58, 87 - Math.floor(i / 16)),
    deadline,
    summary,
    newMatch: i < 12,
  }
}
const activities: Activity[] = [
  {
    id: 'interview',
    kind: 'Interview',
    when: 'Today',
    time: '10:30 AM',
    jobId: 'demo-6',
    note: 'Technical interview · 45 minutes. Review your API project and prepare a question about testing.',
  },
  {
    id: 'deadline-1',
    kind: 'Deadline',
    when: 'Today',
    time: '2:00 PM',
    jobId: 'demo-3',
    note: 'Check the project summary and eligibility details before the demo deadline.',
  },
  {
    id: 'draft',
    kind: 'Draft',
    when: 'Today',
    time: '4:30 PM',
    jobId: 'demo-1',
    note: 'Read through a sample enquiry. This preview has no recipient or sending controls.',
  },
  {
    id: 'approval',
    kind: 'Approval',
    when: 'Today',
    time: '6:00 PM',
    jobId: 'demo-5',
    note: 'A fictional application package is waiting for review. The demo cannot grant approval.',
  },
  {
    id: 'deadline-2',
    kind: 'Deadline',
    when: 'Today',
    time: '8:00 PM',
    jobId: 'demo-4',
    note: 'Review the sample data project and education section.',
  },
  {
    id: 'deadline-3',
    kind: 'Deadline',
    when: 'Tomorrow',
    time: '11:00 AM',
    jobId: 'demo-7',
    note: 'Check the sample internship description and location.',
  },
]
export function demo(): WorkspaceData {
  return {
    name: 'Alex Morgan',
    date: 'Monday, June 8, 2026',
    skills: ['Python', 'PyTorch', 'NLP', 'FastAPI', 'SQL', 'TypeScript'],
    roles: Array.from({ length: 500 }, (_, i) => role(i)),
    activities,
  }
}
