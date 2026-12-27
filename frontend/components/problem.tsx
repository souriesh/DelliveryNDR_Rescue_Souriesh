import type { Problem } from "@/lib/api";

const PROBLEMS = {
  backend: {
    title: "The backend is not running",
    help: "Start it from the backend folder, then this page reconnects by itself:",
    command: "uv run uvicorn main:app",
  },
  database: {
    title: "The database is not reachable",
    help: "Start it from the backend folder:",
    command: "docker compose up -d --wait",
  },
  unknown: {
    title: "The backend returned an error",
    help: "Check the terminal where it is running. If tables are missing, run this and restart it:",
    command: "uv run alembic upgrade head",
  },
};

export function ProblemNotice({ problem }: { problem: Problem }) {
  return (
    <div role="alert" className="border-b border-bad/30 bg-bad-soft px-4 py-3 text-sm sm:px-8">
      <strong className="font-semibold text-bad">{PROBLEMS[problem].title}.</strong> {PROBLEMS[problem].help}{" "}
      <code className="rounded bg-background px-1.5 py-0.5 font-mono">{PROBLEMS[problem].command}</code>
    </div>
  );
}
