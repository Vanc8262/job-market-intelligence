/** The pages in the order the header lists them. */
export const ROUTES = [
  { path: "/", label: "Overview", question: "What does the market look like today?" },
  { path: "/skills", label: "Skills", question: "Which skills are in demand, and how sure are we?" },
  { path: "/roles", label: "Roles", question: "Which roles are hiring?" },
  { path: "/employers", label: "Employers", question: "Who is hiring?" },
  {
    path: "/locations-pay",
    label: "Locations & pay",
    question: "Where are the roles, and what do they pay?",
  },
  { path: "/pipeline", label: "Pipeline", question: "Is today's data healthy?" },
  { path: "/project", label: "Project", question: "Where does the project stand?" },
] as const;

export type RoutePath = (typeof ROUTES)[number]["path"];
