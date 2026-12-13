import type { NextRequest } from "next/server";
import { rejectWorkspaceSession } from "@/lib/server/workspace-session";
import { workspaceGateway } from "@/lib/server/workspaces";

export async function GET(request: NextRequest) {
  const rejected = rejectWorkspaceSession(request);

  if (rejected) return rejected;

  return workspaceGateway(
    request,
    "memory",
    undefined,
    false,
    "internal",
  );
}
