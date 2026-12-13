import type { NextRequest } from "next/server";
import { rejectWorkspaceSession } from "@/lib/server/workspace-session";
import { careerGateway } from "@/lib/server/career";

export function POST(request: NextRequest) {
  return rejectWorkspaceSession(request) ?? careerGateway(request, "candidate-preview");
}
